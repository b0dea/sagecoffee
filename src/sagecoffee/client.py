"""High-level client facade for Sage Coffee library."""

import asyncio
import time
from collections.abc import AsyncIterator, Callable
from contextlib import aclosing
from typing import Any

from sagecoffee.auth import AuthClient
from sagecoffee.capabilities import (
    RemoteWakeDisabledError,
    UnsupportedCommandError,
    is_read_only,
    refuses_remote_wake,
)
from sagecoffee.http_api import (
    DEFAULT_APP,
    BrevilleApiClient,
    merge_wake_schedule,
    same_wake_schedules,
    turn_off_wake_schedules,
    without_wake_schedule,
)
from sagecoffee.logging import get_logger
from sagecoffee.models import Appliance, DeviceState, TokenSet
from sagecoffee.store import ConfigStore
from sagecoffee.ws_client import BrevilleWsClient

logger = get_logger("client")

# How long a wake schedule list this client wrote stands in for the reported
# one. The machine normally reports a write within seconds.
WRITTEN_SCHEDULES_TRUSTED_SECONDS = 30


class TokenManager:
    """
    Manages OAuth tokens with automatic refresh.

    Provides thread-safe token access with refresh locking
    to prevent concurrent refresh stampedes.
    """

    def __init__(
        self,
        auth_client: AuthClient,
        initial_tokens: TokenSet | None = None,
        store: ConfigStore | None = None,
        skew_seconds: int = 60,
    ):
        """
        Initialize the token manager.

        Args:
            auth_client: AuthClient for refreshing tokens
            initial_tokens: Optional initial token set
            store: Optional ConfigStore to persist tokens
            skew_seconds: Refresh this many seconds before expiry
        """
        self._auth_client = auth_client
        self._tokens = initial_tokens
        self._store = store
        self._skew_seconds = skew_seconds
        self._lock = asyncio.Lock()

    @property
    def tokens(self) -> TokenSet | None:
        """Get the current token set."""
        return self._tokens

    @tokens.setter
    def tokens(self, value: TokenSet) -> None:
        """Set the token set and persist if store is configured."""
        self._tokens = value
        if self._store and value.refresh_token:
            self._store.save_token_set(value)

    def has_valid_tokens(self) -> bool:
        """Check if we have non-expired tokens."""
        if not self._tokens:
            return False
        return not self._tokens.is_expired(self._skew_seconds)

    async def get_id_token(self) -> str:
        """
        Get a valid id_token, refreshing if necessary.

        Returns:
            Valid id_token

        Raises:
            ValueError: If no tokens are available
        """
        async with self._lock:
            if not self._tokens:
                raise ValueError("No tokens available")

            if self._tokens.is_expired(self._skew_seconds):
                logger.debug("Token expired, refreshing")
                await self._refresh()

            if not self._tokens.id_token:
                raise ValueError("No id_token available after refresh")

            return self._tokens.id_token

    async def get_access_token(self) -> str:
        """
        Get a valid access_token, refreshing if necessary.

        Returns:
            Valid access_token

        Raises:
            ValueError: If no tokens are available
        """
        async with self._lock:
            if not self._tokens:
                raise ValueError("No tokens available")

            if self._tokens.is_expired(self._skew_seconds):
                logger.debug("Token expired, refreshing")
                await self._refresh()

            if not self._tokens.access_token:
                raise ValueError("No access_token available after refresh")

            return self._tokens.access_token

    async def refresh(self) -> TokenSet:
        """
        Force a token refresh.

        Returns:
            Fresh TokenSet
        """
        async with self._lock:
            await self._refresh()
            if not self._tokens:
                raise ValueError("Refresh failed")
            return self._tokens

    async def _refresh(self) -> None:
        """Internal refresh (must hold lock)."""
        if not self._tokens or not self._tokens.refresh_token:
            raise ValueError("No refresh_token available")

        new_tokens = await self._auth_client.refresh(self._tokens.refresh_token)
        self.tokens = new_tokens
        logger.debug("Tokens refreshed successfully")

    def auth0_sub(self) -> str | None:
        """Get the Auth0 subject from current tokens."""
        if not self._tokens:
            return None
        return self._tokens.auth0_sub()


class SageCoffeeClient:
    """
    High-level client for controlling Sage/Breville coffee machines.

    Combines authentication, REST API, and WebSocket functionality
    into a single convenient interface.
    """

    def __init__(
        self,
        client_id: str,
        refresh_token: str | None = None,
        tokens: TokenSet | None = None,
        store: ConfigStore | None = None,
        app: str | None = DEFAULT_APP,
        httpx_client: Any | None = None,
        ssl_context: Any | None = None,
        on_raw_message: Callable[[dict[str, Any]], None] | None = None,
    ):
        """
        Initialize the Sage Coffee client.

        Args:
            client_id: OAuth client ID
            refresh_token: Optional refresh token (creates TokenSet if provided)
            tokens: Optional existing TokenSet
            store: Optional ConfigStore for persistence
            app: App identifier for API requests (None falls back to DEFAULT_APP)
            httpx_client: Optional pre-configured httpx.AsyncClient
            ssl_context: Optional pre-configured SSL context for WebSocket
            on_raw_message: Optional callback given every WebSocket message as received
        """
        self._on_raw_message = on_raw_message
        self._client_id = client_id
        # Callers (e.g. a stale Home Assistant config entry) may pass None here;
        # normalise it so it never reaches a request header or the WebSocket URL.
        self._app = app or DEFAULT_APP
        self._store = store
        self._httpx_client = httpx_client
        self._ssl_context = ssl_context

        # Set up auth client
        self._auth_client = AuthClient(client_id, httpx_client)

        # Set up tokens
        if tokens:
            initial_tokens = tokens
        elif refresh_token:
            initial_tokens = TokenSet(refresh_token=refresh_token)
        elif store:
            initial_tokens = store.get_token_set()
        else:
            initial_tokens = None

        # Set up token manager
        self._token_manager = TokenManager(
            self._auth_client,
            initial_tokens,
            store,
        )

        # Set up API client (lazy)
        self._api_client: BrevilleApiClient | None = None

        # Set up WS client (lazy)
        self._ws_client: BrevilleWsClient | None = None

        # Discovered appliances
        self._appliances: list[Appliance] | None = None

        # Wake schedules: one change at a time per appliance, and the list last
        # written (with when), since the machine reports a write seconds later.
        self._schedule_locks: dict[str, asyncio.Lock] = {}
        self._written_schedules: dict[str, tuple[float, list[dict[str, Any]]]] = {}

    @classmethod
    def from_config(cls, store: ConfigStore) -> "SageCoffeeClient":
        """
        Create a client from a ConfigStore.

        Args:
            store: ConfigStore with credentials

        Returns:
            Configured SageCoffeeClient

        Raises:
            ValueError: If store is not configured
        """
        if not store.is_configured():
            raise ValueError("ConfigStore is not configured (missing client_id or refresh_token)")

        return cls(
            client_id=store.client_id,  # type: ignore
            store=store,
            app=store.app,
        )

    @property
    def token_manager(self) -> TokenManager:
        """Get the token manager."""
        return self._token_manager

    @property
    def tokens(self) -> TokenSet | None:
        """Get the current tokens."""
        return self._token_manager.tokens

    def _get_api_client(self) -> BrevilleApiClient:
        """Get or create the API client."""
        if self._api_client is None:
            self._api_client = BrevilleApiClient(
                get_id_token=self._token_manager.get_id_token,
                refresh_token_callback=self._token_manager.refresh,
                app=self._app,
                http_client=self._httpx_client,
            )
        return self._api_client

    def _get_ws_client(self) -> BrevilleWsClient:
        """Get or create the WebSocket client."""
        if self._ws_client is None:
            self._ws_client = BrevilleWsClient(
                get_id_token=self._token_manager.get_id_token,
                refresh_token_callback=self._token_manager.refresh,
                on_raw_message=self._on_raw_message,
                ssl_context=self._ssl_context,
            )
        return self._ws_client

    async def close(self) -> None:
        """Close all connections."""
        if self._api_client:
            await self._api_client.close()
            self._api_client = None

        if self._ws_client:
            await self._ws_client.disconnect()
            self._ws_client = None

        await self._auth_client.close()

        self._appliances = None

    # Authentication methods

    async def bootstrap(self, username: str, password: str) -> TokenSet:
        """
        Bootstrap authentication with username/password.

        This should only be used once to obtain a refresh_token.
        After that, use the refresh_token for authentication.

        Args:
            username: User's email address
            password: User's password

        Returns:
            TokenSet with tokens

        Raises:
            MfaRequiredError: If the account needs a one-time code (see bootstrap_mfa)
        """
        tokens = await self._auth_client.password_realm_login(username, password)
        self._token_manager.tokens = tokens
        logger.info("Bootstrap successful")
        return tokens

    async def bootstrap_mfa(self, mfa_token: str, otp: str) -> TokenSet:
        """
        Complete a bootstrap for an account with MFA enabled.

        Args:
            mfa_token: The token from the MfaRequiredError raised by bootstrap
            otp: The one-time code from the user's authenticator app

        Returns:
            TokenSet with tokens
        """
        tokens = await self._auth_client.mfa_otp_login(mfa_token, otp)
        self._token_manager.tokens = tokens
        logger.info("Bootstrap successful")
        return tokens

    async def refresh_tokens(self) -> TokenSet:
        """
        Refresh the current tokens.

        Returns:
            Fresh TokenSet
        """
        return await self._token_manager.refresh()

    # Appliance discovery

    async def list_appliances(self) -> list[Appliance]:
        """
        List all appliances for the current user.

        Returns:
            List of Appliance objects
        """
        sub = self._token_manager.auth0_sub()
        if not sub:
            # Need to refresh to get id_token with sub
            await self._token_manager.refresh()
            sub = self._token_manager.auth0_sub()
            if not sub:
                raise ValueError("Could not determine Auth0 user ID")

        api = self._get_api_client()
        self._appliances = await api.list_appliances(sub)
        return self._appliances

    async def get_appliance(self, serial: str | None = None) -> Appliance:
        """
        Get a specific appliance, or the first one if serial not specified.

        Args:
            serial: Optional serial number

        Returns:
            Appliance object

        Raises:
            ValueError: If no appliances found or serial not found
        """
        if self._appliances is None:
            await self.list_appliances()

        if not self._appliances:
            raise ValueError("No appliances found")

        if serial:
            for appliance in self._appliances:
                if appliance.serial_number == serial:
                    return appliance
            raise ValueError(f"Appliance {serial} not found")

        return self._appliances[0]

    async def _get_writable_appliance(self, serial: str | None = None) -> Appliance:
        """Get an appliance to send a command to, refusing models that ignore commands."""
        appliance = await self.get_appliance(serial)
        if is_read_only(appliance.model):
            raise UnsupportedCommandError(
                f"{appliance.model} ({appliance.serial_number}) reports its state but "
                "does not apply commands sent through the cloud"
            )
        return appliance

    async def _require_auth0_sub(self) -> str:
        """The logged-in account's id, refreshing the tokens once if it is not known yet."""
        sub = self._token_manager.auth0_sub()
        if not sub:
            await self._token_manager.refresh()
            sub = self._token_manager.auth0_sub()
        if not sub:
            raise ValueError("Could not determine Auth0 user ID")
        return sub

    async def pair_appliance(
        self,
        serial: str,
        model: str,
        token: str,
        timezone: str,
        wifi_mac: str | None = None,
    ) -> dict[str, Any]:
        """
        Link an appliance to the logged-in account.

        ``token`` is the code of the pairing session the appliance is showing
        (see sagecoffee.pairing.parse_onboarding_link); ``serial`` is read from
        the appliance over Bluetooth (sagecoffee.ble.read_identity).
        """
        sub = await self._require_auth0_sub()
        response = await self._get_api_client().pair_appliance(
            sub, serial, model, token, timezone, wifi_mac
        )
        self._appliances = None
        return response

    async def unpair_appliance(self, serial: str) -> dict[str, Any]:
        """Remove an appliance from the logged-in account."""
        sub = await self._require_auth0_sub()
        response = await self._get_api_client().unpair_appliance(sub, serial)
        self._appliances = None
        return response

    # REST API methods

    async def wake(self, serial: str | None = None) -> dict[str, Any]:
        """
        Wake up an appliance.

        Args:
            serial: Appliance serial (auto-selects if only one appliance)

        Returns:
            API response
        """
        appliance = await self._get_writable_appliance(serial)
        # A machine with remote power-on off ignores the command, but the cloud
        # keeps it and applies it later, so the state is read first. fetch_state
        # answers from memory only while the stream is being read.
        current = await self.fetch_state(appliance.serial_number)
        if refuses_remote_wake(current.reported):
            raise RemoteWakeDisabledError
        api = self._get_api_client()
        return await api.wake(appliance.serial_number)

    async def sleep(self, serial: str | None = None) -> dict[str, Any]:
        """
        Put an appliance to sleep.

        Args:
            serial: Appliance serial (auto-selects if only one appliance)

        Returns:
            API response
        """
        appliance = await self._get_writable_appliance(serial)
        api = self._get_api_client()
        return await api.sleep(appliance.serial_number)

    async def set_state(self, state: str, serial: str | None = None) -> dict[str, Any]:
        """
        Set the appliance state.

        Args:
            state: State to set (e.g., "ready", "asleep")
            serial: Appliance serial (auto-selects if only one appliance)

        Returns:
            API response
        """
        appliance = await self._get_writable_appliance(serial)
        api = self._get_api_client()
        return await api.set_coffee_params(appliance.serial_number, {"state": state})

    async def set_coffee_params(
        self,
        params: dict[str, Any],
        serial: str | None = None,
    ) -> dict[str, Any]:
        """
        Set coffee parameters on an appliance.

        Args:
            params: Parameters to set
            serial: Appliance serial (auto-selects if only one appliance)

        Returns:
            API response
        """
        appliance = await self._get_writable_appliance(serial)
        api = self._get_api_client()
        return await api.set_coffee_params(appliance.serial_number, params)

    # -------------------------------------------------------------------------
    # Configuration methods
    # -------------------------------------------------------------------------

    async def set_volume(self, volume: int, serial: str | None = None) -> dict[str, Any]:
        """Set the beep/sound volume (0-100)."""
        appliance = await self._get_writable_appliance(serial)
        api = self._get_api_client()
        return await api.set_volume(appliance.serial_number, volume)

    async def set_brightness(self, brightness: int, serial: str | None = None) -> dict[str, Any]:
        """Set the display brightness (0-100)."""
        appliance = await self._get_writable_appliance(serial)
        api = self._get_api_client()
        return await api.set_brightness(appliance.serial_number, brightness)

    async def set_color_theme(self, theme: str, serial: str | None = None) -> dict[str, Any]:
        """Set the display color theme (dark or light)."""
        appliance = await self._get_writable_appliance(serial)
        api = self._get_api_client()
        return await api.set_color_theme(appliance.serial_number, theme)

    async def set_appliance_name(self, name: str, serial: str | None = None) -> dict[str, Any]:
        """Set the appliance name."""
        appliance = await self.get_appliance(serial)
        api = self._get_api_client()
        return await api.set_appliance_name(appliance.serial_number, name)

    async def set_work_light_brightness(self, brightness: int, serial: str | None = None) -> dict[str, Any]:
        """Set the work light (cup warmer) brightness (0-100)."""
        appliance = await self._get_writable_appliance(serial)
        api = self._get_api_client()
        return await api.set_work_light_brightness(appliance.serial_number, brightness)

    async def get_wake_schedule(self, serial: str | None = None) -> list[dict[str, Any]]:
        """Get the current wake schedules, e.g. [{"cron": "20 6 * * 1-5", "on": True}]."""
        appliance = await self.get_appliance(serial)
        return await self._current_wake_schedules(appliance.serial_number)

    async def _current_wake_schedules(self, serial: str) -> list[dict[str, Any]]:
        """
        The schedules to show or to merge a change into.

        That is the list written a moment ago, until the machine reports it or
        the wait runs out; after that, whatever the machine reports.
        """
        reported = (await self.fetch_state(serial)).wake_schedule
        written = self._written_schedules.get(serial)
        if written is None:
            return reported
        written_at, schedules = written
        expired = time.monotonic() - written_at > WRITTEN_SCHEDULES_TRUSTED_SECONDS
        if expired or same_wake_schedules(reported, schedules):
            del self._written_schedules[serial]
            return reported
        return schedules

    def _schedule_lock(self, serial: str) -> asyncio.Lock:
        return self._schedule_locks.setdefault(serial, asyncio.Lock())

    def _remember_written_schedules(self, serial: str, schedules: list[dict[str, Any]]) -> None:
        self._written_schedules[serial] = (time.monotonic(), schedules)

    async def set_wake_schedules(
        self,
        schedules: list[dict[str, Any]],
        serial: str | None = None,
    ) -> dict[str, Any]:
        """Replace the full list of wake schedules (must not be empty)."""
        appliance = await self._get_writable_appliance(serial)
        api = self._get_api_client()
        async with self._schedule_lock(appliance.serial_number):
            response = await api.set_wake_schedules(appliance.serial_number, schedules)
            self._remember_written_schedules(appliance.serial_number, schedules)
            return response

    async def set_wake_schedule(
        self,
        cron: str,
        enabled: bool = True,
        serial: str | None = None,
    ) -> dict[str, Any]:
        """
        Add or update a wake schedule using cron format (e.g., "20 6 * * 1-5").

        Existing schedules are kept; one with the same cron is updated.
        """
        appliance = await self._get_writable_appliance(serial)
        api = self._get_api_client()
        async with self._schedule_lock(appliance.serial_number):
            existing = await self._current_wake_schedules(appliance.serial_number)
            response = await api.set_wake_schedule(
                appliance.serial_number, cron, enabled, existing
            )
            self._remember_written_schedules(
                appliance.serial_number, merge_wake_schedule(existing, cron, enabled)
            )
            return response

    async def disable_wake_schedule(
        self,
        serial: str | None = None,
        cron: str | None = None,
    ) -> dict[str, Any] | None:
        """
        Turn off all wake schedules, or only the one matching ``cron``.

        The schedules are kept so they can be turned on again.
        Returns None if there were no schedules to disable.
        """
        appliance = await self._get_writable_appliance(serial)
        api = self._get_api_client()
        async with self._schedule_lock(appliance.serial_number):
            existing = await self._current_wake_schedules(appliance.serial_number)
            response = await api.disable_wake_schedule(appliance.serial_number, existing, cron)
            turned_off = turn_off_wake_schedules(existing, cron)
            if turned_off is not None:
                self._remember_written_schedules(appliance.serial_number, turned_off)
            return response

    async def remove_wake_schedule(
        self,
        cron: str | None = None,
        serial: str | None = None,
    ) -> dict[str, Any] | None:
        """
        Delete the wake schedule matching ``cron``, or every schedule when it is None.

        Returns None without a request if there was nothing to delete.
        """
        appliance = await self._get_writable_appliance(serial)
        api = self._get_api_client()
        async with self._schedule_lock(appliance.serial_number):
            existing = await self._current_wake_schedules(appliance.serial_number)
            kept = [] if cron is None else without_wake_schedule(existing, cron)
            if kept is None or not existing:
                return None
            response = await api.set_wake_schedules(appliance.serial_number, kept)
            self._remember_written_schedules(appliance.serial_number, kept)
            return response

    async def set_auto_off_minutes(self, minutes: int, serial: str | None = None) -> dict[str, Any]:
        """
        Set how long the appliance stays on untouched before it switches itself off.

        Only AUTO_OFF_MINUTES are accepted. A BES995 answers any other value by
        going back to 20 minutes, so those are refused here.
        """
        if minutes not in AUTO_OFF_MINUTES:
            allowed = ", ".join(str(m) for m in AUTO_OFF_MINUTES)
            raise ValueError(f"Auto-off must be one of {allowed} minutes, not {minutes}")
        return await self.set_coffee_params({"cfg": {"idle_time": minutes}}, serial)

    async def set_temperature_unit(self, unit: str, serial: str | None = None) -> dict[str, Any]:
        """
        Set the unit the appliance's own screen shows: one of TEMPERATURE_UNITS.

        Reports stay in Celsius.
        """
        if unit not in TEMPERATURE_UNITS:
            raise ValueError(f"The unit is one of {', '.join(TEMPERATURE_UNITS)}, not {unit}")
        return await self.set_coffee_params({"cfg": {"temp_unit": TEMPERATURE_UNITS[unit]}}, serial)

    # The methods below remain disabled until confirmed supported.
    #
    # async def set_grind_size(self, size: int, serial: str | None = None) -> dict[str, Any]:
    #     """Set the grind size (1-45)."""
    #     appliance = await self.get_appliance(serial)
    #     api = self._get_api_client()
    #     return await api.set_grind_size(appliance.serial_number, size)
    #
    # async def set_brew_temp(self, temp: float, serial: str | None = None) -> dict[str, Any]:
    #     """Set the brew boiler temperature in Celsius."""
    #     appliance = await self.get_appliance(serial)
    #     api = self._get_api_client()
    #     return await api.set_brew_temp(appliance.serial_number, temp)
    #
    # async def set_steam_temp(self, temp: float, serial: str | None = None) -> dict[str, Any]:
    #     """Set the steam boiler temperature in Celsius."""
    #     appliance = await self.get_appliance(serial)
    #     api = self._get_api_client()
    #     return await api.set_steam_temp(appliance.serial_number, temp)
    #
    # async def set_auto_off_time(self, minutes: int, serial: str | None = None) -> dict[str, Any]:
    #     """Set the auto-off idle time in minutes."""
    #     appliance = await self.get_appliance(serial)
    #     api = self._get_api_client()
    #     return await api.set_auto_off_time(appliance.serial_number, minutes)
    #
    # async def set_temp_unit(self, celsius: bool = True, serial: str | None = None) -> dict[str, Any]:
    #     """Set temperature unit (Celsius or Fahrenheit)."""
    #     appliance = await self.get_appliance(serial)
    #     api = self._get_api_client()
    #     return await api.set_temp_unit(appliance.serial_number, celsius)
    #
    # -------------------------------------------------------------------------

    # WebSocket methods

    async def connect_state_stream(
        self,
        serial: str | None = None,
        subscribe_all: bool = True,
    ) -> BrevilleWsClient:
        """
        Connect to the state stream WebSocket.

        Args:
            serial: Specific appliance serial to subscribe to
            subscribe_all: If True and no serial, subscribe to all appliances

        Returns:
            Connected BrevilleWsClient
        """
        ws = self._get_ws_client()
        await ws.connect()

        if serial:
            # Subscribe to specific appliance
            appliance = await self.get_appliance(serial)
            await ws.add_appliance(
                appliance.serial_number,
                app=self._app,
                model=appliance.model,
            )
        elif subscribe_all:
            # Subscribe to all appliances
            appliances = await self.list_appliances()
            for appliance in appliances:
                await ws.add_appliance(
                    appliance.serial_number,
                    app=self._app,
                    model=appliance.model,
                )

        return ws

    async def tail_state(
        self,
        serial: str | None = None,
        subscribe_all: bool = True,
        auto_reconnect: bool = True,
    ) -> AsyncIterator[DeviceState]:
        """
        Stream state updates for appliances.

        Args:
            serial: Specific appliance serial to subscribe to
            subscribe_all: If True and no serial, subscribe to all appliances
            auto_reconnect: If False, the stream ends or raises when the
                connection is lost. With True it reconnects for good and the
                caller cannot tell a dead connection from a quiet machine.

        Yields:
            DeviceState objects as they arrive
        """
        ws = await self.connect_state_stream(serial, subscribe_all)
        async for state in ws.listen_states(auto_reconnect):
            yield state

    def get_last_state(self, serial: str | None = None) -> DeviceState | None:
        """
        Get the last known state for an appliance.

        Args:
            serial: Appliance serial number

        Returns:
            Last known DeviceState, or None
        """
        if self._ws_client:
            return self._ws_client.get_last_state(serial)
        return None

    async def fetch_state(self, serial: str | None = None, timeout: float = 15.0) -> DeviceState:
        """
        Get the current state for an appliance, waiting for one if needed.

        Returns the last known state if the state stream already delivered
        one. Otherwise, if a state stream is running, waits for it to deliver
        a state; if not, opens one for this appliance.

        Args:
            serial: Appliance serial (auto-selects if only one appliance)
            timeout: Seconds to wait for a state report

        Raises:
            TimeoutError: If no state arrives in time
        """
        appliance = await self.get_appliance(serial)
        serial = appliance.serial_number

        # Cached states are only current while a stream is being read. One left
        # by an earlier one-off read below says nothing about the machine now.
        streaming = self._ws_client is not None and self._ws_client.is_listening

        state = self.get_last_state(serial) if streaming else None
        if state is not None:
            return state

        async with asyncio.timeout(timeout):
            if streaming:
                # Someone else is consuming the stream; wait for it to deliver.
                while (state := self.get_last_state(serial)) is None:
                    await asyncio.sleep(0.2)
                return state

            ws = await self.connect_state_stream(serial)
            async with aclosing(ws.listen_states()) as states:
                async for state in states:
                    if state.serial_number == serial:
                        return state

        raise TimeoutError(f"No state received for {serial}")

    # Context manager

    async def __aenter__(self) -> "SageCoffeeClient":
        """Async context manager entry."""
        return self

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        """Async context manager exit."""
        await self.close()


# Settings confirmed on a BES995 (firmware sompro_image 2.13.11). The vendor app
# writes neither; the appliance applies both when sent as {"cfg": {...}}.
AUTO_OFF_MINUTES = (5, 10, 15, 20)
# The names of the screen's temperature units and the numbers the appliance uses.
TEMPERATURE_UNITS = {"celsius": 0, "fahrenheit": 1}
