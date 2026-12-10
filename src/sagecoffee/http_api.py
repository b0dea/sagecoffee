"""REST API client for Breville/Sage appliances."""

import asyncio
import re
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import quote

import httpx

from sagecoffee.logging import get_logger, redact_dict
from sagecoffee.models import Appliance

logger = get_logger("http_api")

# API base URLs
API_BASE_URL = "https://iot-api.breville.com"
APPLIANCE_API_BASE = f"{API_BASE_URL}/appliance/v1"
USER_API_BASE = f"{API_BASE_URL}/user/v2"

# App identifiers, one per brand (sent as the "app" header and WebSocket param)
APP_SAGE = "sageCoffee"
APP_BREVILLE = "brevilleCoffee"
APP_LELIT = "lelitCoffee"
APPS = (APP_SAGE, APP_BREVILLE, APP_LELIT)

# Default app identifier
DEFAULT_APP = APP_SAGE


def _cron_key(cron: Any) -> tuple[str, ...]:
    """Normalise a cron expression for comparison ("00 7 * * 1" == "0 7 * * 1")."""
    if not isinstance(cron, str):
        return ()
    fields = [re.sub(r"\d+", lambda m: str(int(m.group())), f) for f in cron.split()]
    if len(fields) >= 5:
        # The app writes weekdays as "1-5", Home Assistant as "1,2,3,4,5".
        fields[-1] = _expand_days(fields[-1])
    return tuple(fields)


def same_cron(a: Any, b: Any) -> bool:
    """Check if two cron expressions describe the same schedule.

    The app writes zero-padded fields (e.g. "00 7 * * 1"), so a plain string
    comparison would miss schedules created there.
    """
    key = _cron_key(a)
    return bool(key) and key == _cron_key(b)


def merge_wake_schedule(
    schedules: list[dict[str, Any]], cron: str, enabled: bool = True
) -> list[dict[str, Any]]:
    """
    Add or update one entry in a list of wake schedules.

    An entry with the same cron (see same_cron) is updated in place, otherwise
    a new entry is appended. The input list is not modified.
    """
    merged = [dict(s) for s in schedules]
    for entry in merged:
        if same_cron(entry.get("cron"), cron):
            entry["on"] = enabled
            return merged
    merged.append({"cron": cron, "on": enabled})
    return merged


class BrevilleApiClient:
    """
    REST API client for Breville/Sage appliances.

    Handles authentication headers, retry logic, and token refresh.
    """

    def __init__(
        self,
        get_id_token: Callable[[], Awaitable[str]],
        refresh_token_callback: Callable[[], Awaitable[None]] | None = None,
        app: str | None = DEFAULT_APP,
        http_client: httpx.AsyncClient | None = None,
    ):
        """
        Initialize the API client.

        Args:
            get_id_token: Async callable that returns the current id_token
            refresh_token_callback: Async callable to refresh tokens on 401
            app: App identifier for requests (None falls back to DEFAULT_APP)
            http_client: Optional httpx client (for testing)
        """
        self._get_id_token = get_id_token
        self._refresh_callback = refresh_token_callback
        # A None app would end up as a None header value, which httpx rejects
        # with an opaque TypeError, so fall back to the default identifier.
        self._app = app or DEFAULT_APP
        self._http_client = http_client
        self._owns_client = http_client is None

    async def _get_client(self) -> httpx.AsyncClient:
        """Get or create the HTTP client."""
        if self._http_client is None:
            self._http_client = httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=10.0))
        return self._http_client

    async def close(self) -> None:
        """Close the HTTP client if we own it."""
        if self._owns_client and self._http_client is not None:
            await self._http_client.aclose()
            self._http_client = None

    async def _get_headers(self) -> dict[str, str]:
        """Get the required headers for API requests."""
        id_token = await self._get_id_token()
        return {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "app": self._app,
            "sf-id-token": id_token,
        }

    async def request(
        self,
        method: str,
        path: str,
        json: dict[str, Any] | None = None,
        params: dict[str, str] | None = None,
        retry_on_401: bool = True,
    ) -> dict[str, Any]:
        """
        Make an API request.

        Args:
            method: HTTP method (GET, POST, etc.)
            path: API path (will be appended to base URL)
            json: JSON body for the request
            params: Query parameters
            retry_on_401: Whether to retry with refreshed token on 401

        Returns:
            Response JSON as dictionary

        Raises:
            httpx.HTTPStatusError: If request fails after retries
        """
        client = await self._get_client()
        headers = await self._get_headers()

        # Build full URL
        if path.startswith("http"):
            url = path
        elif path.startswith("/"):
            url = f"{API_BASE_URL}{path}"
        else:
            url = f"{API_BASE_URL}/{path}"

        logger.debug(
            "API request: %s %s",
            method,
            url,
        )
        if json:
            logger.debug("Request body: %s", redact_dict(json))

        try:
            response = await client.request(
                method=method,
                url=url,
                headers=headers,
                json=json,
                params=params,
            )

            # Handle 401 with retry
            if response.status_code == 401 and retry_on_401 and self._refresh_callback:
                logger.info("Got 401, refreshing token and retrying")
                await self._refresh_callback()
                headers = await self._get_headers()
                response = await client.request(
                    method=method,
                    url=url,
                    headers=headers,
                    json=json,
                    params=params,
                )

            # Handle 429 with backoff
            if response.status_code == 429:
                retry_after = int(response.headers.get("Retry-After", "5"))
                logger.warning("Rate limited, waiting %d seconds", retry_after)
                await asyncio.sleep(retry_after)
                response = await client.request(
                    method=method,
                    url=url,
                    headers=headers,
                    json=json,
                    params=params,
                )

            logger.debug(
                "API response: %s %s -> %d (%d bytes)",
                method,
                url,
                response.status_code,
                len(response.content),
            )

            response.raise_for_status()

            # Handle empty responses
            if response.status_code == 204 or not response.content:
                return {}

            return response.json()

        except httpx.HTTPStatusError as e:
            logger.error(
                "API error: %s %s -> %d",
                method,
                url,
                e.response.status_code,
            )
            raise

    async def raw_post(self, path: str, json: dict[str, Any]) -> dict[str, Any]:
        """
        Make a raw POST request.

        Args:
            path: API path
            json: JSON body

        Returns:
            Response JSON
        """
        return await self.request("POST", path, json=json)

    async def raw_get(self, path: str, params: dict[str, str] | None = None) -> dict[str, Any]:
        """
        Make a raw GET request.

        Args:
            path: API path
            params: Query parameters

        Returns:
            Response JSON
        """
        return await self.request("GET", path, params=params)

    # Appliance endpoints

    async def set_coffee_params(
        self,
        serial: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        """
        Set coffee parameters on an appliance.

        Args:
            serial: Appliance serial number
            payload: Parameters to set (e.g., {"state": "ready"})

        Returns:
            Response JSON
        """
        path = f"{APPLIANCE_API_BASE}/appliances/{serial}/set-coffeeParams"
        return await self.request("POST", path, json=payload)

    async def wake(self, serial: str) -> dict[str, Any]:
        """
        Wake up an appliance.

        Args:
            serial: Appliance serial number

        Returns:
            Response JSON
        """
        logger.info("Waking appliance %s", serial)
        return await self.set_coffee_params(serial, {"state": "ready"})

    async def sleep(self, serial: str) -> dict[str, Any]:
        """
        Put an appliance to sleep.

        Args:
            serial: Appliance serial number

        Returns:
            Response JSON
        """
        logger.info("Putting appliance %s to sleep", serial)
        return await self.set_coffee_params(serial, {"state": "asleep"})

    # -------------------------------------------------------------------------
    # Configuration endpoints
    # -------------------------------------------------------------------------

    async def set_volume(self, serial: str, volume: int) -> dict[str, Any]:
        """Set the beep/sound volume (0-100)."""
        logger.info("Setting volume to %d for %s", volume, serial)
        return await self.set_coffee_params(serial, {"cfg": {"vol": volume}})

    async def set_brightness(self, serial: str, brightness: int) -> dict[str, Any]:
        """Set the display brightness (0-100)."""
        logger.info("Setting brightness to %d for %s", brightness, serial)
        return await self.set_coffee_params(serial, {"cfg": {"brightness": brightness}})

    async def set_color_theme(self, serial: str, theme: str) -> dict[str, Any]:
        """Set the display color theme (dark or light)."""
        logger.info("Setting color theme to %s for %s", theme, serial)
        return await self.set_coffee_params(serial, {"cfg": {"theme": theme}})

    async def set_appliance_name(self, serial: str, name: str) -> dict[str, Any]:
        """Set the appliance name."""
        logger.info("Setting appliance name to %s for %s", name, serial)
        path = f"{APPLIANCE_API_BASE}/appliances/{serial}/name"
        return await self.request("POST", path, json={"applianceName": name})

    async def set_work_light_brightness(self, serial: str, brightness: int) -> dict[str, Any]:
        """Set the work light (cup warmer) brightness (0-100)."""
        logger.info("Setting work light brightness to %d for %s", brightness, serial)
        return await self.set_coffee_params(
            serial,
            {"cfg": {"work_light_brightness": brightness}},
        )

    async def set_wake_schedules(
        self, serial: str, schedules: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """
        Replace the full list of wake schedules.

        Each entry is {"cron": "20 6 * * 1-5", "on": True}. An empty list
        removes every schedule.
        """
        if len(schedules) > MAX_WAKE_SCHEDULES:
            raise ValueError(f"An appliance holds at most {MAX_WAKE_SCHEDULES} wake schedules")
        logger.info("Setting %d wake schedule(s) for %s", len(schedules), serial)
        # The appliance ignores an empty list. "none" is what it reports when it
        # has no schedules and what the vendor app sends to delete the last one.
        return await self.set_coffee_params(
            serial, {"cfg": {"wake_schedule": schedules or NO_WAKE_SCHEDULES}}
        )

    async def set_wake_schedule(
        self,
        serial: str,
        cron: str,
        enabled: bool = True,
        existing: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """
        Add or update a wake schedule using cron format (e.g., "20 6 * * 1-5" for 6:20 AM weekdays).

        The appliance keeps a list of schedules and this call replaces it, so
        pass the current schedules as ``existing`` to keep them.
        """
        logger.info("Setting wake schedule '%s' (enabled=%s) for %s", cron, enabled, serial)
        return await self.set_wake_schedules(
            serial, merge_wake_schedule(existing or [], cron, enabled)
        )

    async def disable_wake_schedule(
        self,
        serial: str,
        existing: list[dict[str, Any]],
        cron: str | None = None,
    ) -> dict[str, Any] | None:
        """
        Turn off the given wake schedules (or only the one matching ``cron``).

        Returns None without a request if there is nothing to disable.
        """
        schedules = turn_off_wake_schedules(existing, cron)
        if schedules is None:
            return None
        logger.info("Disabling wake schedule %s for %s", cron or "(all)", serial)
        return await self.set_wake_schedules(serial, schedules)

    # The setters below remain disabled until confirmed supported.
    #
    # async def set_grind_size(self, serial: str, size: int) -> dict[str, Any]:
    #     """Set the grind size (1-45)."""
    #     logger.info("Setting grind size to %d for %s", size, serial)
    #     return await self.set_coffee_params(serial, {"cfg": {"grind": {"size_setting": size}}})
    #
    # async def set_brew_temp(self, serial: str, temp: float) -> dict[str, Any]:
    #     """Set the brew boiler temperature in Celsius."""
    #     logger.info("Setting brew temp to %.1f for %s", temp, serial)
    #     return await self.set_coffee_params(serial, {"cfg": {"boiler": {"temp_sp": temp}}})
    #
    # async def set_steam_temp(self, serial: str, temp: float) -> dict[str, Any]:
    #     """Set the steam boiler temperature in Celsius."""
    #     logger.info("Setting steam temp to %.1f for %s", temp, serial)
    #     return await self.set_coffee_params(serial, {"cfg": {"default": {"steam_temp": temp}}})
    #
    # async def set_auto_off_time(self, serial: str, minutes: int) -> dict[str, Any]:
    #     """Set the auto-off idle time in minutes."""
    #     logger.info("Setting auto-off time to %d minutes for %s", minutes, serial)
    #     return await self.set_coffee_params(serial, {"cfg": {"default": {"idle_time": minutes}}})
    #
    # async def set_temp_unit(self, serial: str, celsius: bool = True) -> dict[str, Any]:
    #     """Set temperature unit (0=Celsius, 1=Fahrenheit)."""
    #     unit = 0 if celsius else 1
    #     logger.info("Setting temp unit to %s for %s", "Celsius" if celsius else "Fahrenheit", serial)
    #     return await self.set_coffee_params(serial, {"cfg": {"default": {"temp_unit": unit}}})
    #
    # -------------------------------------------------------------------------

    # User/discovery endpoints

    async def list_appliances(self, auth0_sub: str) -> list[Appliance]:
        """
        List appliances for a user.

        Args:
            auth0_sub: Auth0 subject (user ID) from id_token

        Returns:
            List of Appliance objects
        """
        # URL-encode the sub (auth0|... -> auth0%7C...)
        encoded_sub = quote(auth0_sub, safe="")
        path = f"{USER_API_BASE}/user/{encoded_sub}/appliances"

        logger.debug("Listing appliances for user")
        response = await self.request("GET", path)

        # Log the shape of the response so an unexpected wrapper can be told
        # apart from a genuinely empty account (see issue #21).
        logger.debug("Appliance list response keys: %s", sorted(response))
        if "appliances" not in response:
            logger.warning(
                "Appliance list response has no 'appliances' key, so no appliances "
                "can be read; unexpected response shape: %s",
                redact_dict(response),
            )

        appliances = []
        for item in response.get("appliances", []):
            try:
                appliances.append(Appliance.model_validate(item))
            except Exception as e:
                logger.warning("Failed to parse appliance: %s", e)

        logger.info("Found %d appliances", len(appliances))
        return appliances


    # Linking an appliance to the account (see sagecoffee/pairing.py)

    async def pair_appliance(
        self,
        auth0_sub: str,
        serial: str,
        model: str,
        token: str,
        timezone: str,
        wifi_mac: str | None = None,
    ) -> dict[str, Any]:
        """
        Link an appliance to the user, as the vendor app does after scanning the QR code.

        Args:
            auth0_sub: Auth0 subject (user ID) from id_token
            serial: Appliance serial number, read from the appliance over Bluetooth
            model: Appliance model, e.g. "BES995"
            token: The pairing session's code (the ``p`` value of the QR link)
            timezone: IANA time zone for the appliance, e.g. "Europe/London"
            wifi_mac: Wi-Fi MAC address; the app sends it only for some cooking appliances
        """
        payload = {
            "serialNumber": serial,
            "model": model,
            "token": token,
            "timezone": timezone,
            "locale": "en_us",
        }
        if wifi_mac:
            payload["wifiMacAddress"] = wifi_mac
        logger.info("Pairing %s appliance with the account", model)
        return await self.request("POST", f"{_user_appliances_url(auth0_sub)}", json=payload)

    async def unpair_appliance(self, auth0_sub: str, serial: str) -> dict[str, Any]:
        """Remove an appliance from the user's account."""
        logger.info("Removing appliance %s from the account", serial)
        return await self.request(
            "DELETE", f"{_user_appliances_url(auth0_sub)}/{quote(serial, safe='')}"
        )


class SyncBrevilleApiClient:
    """Synchronous wrapper for BrevilleApiClient."""

    def __init__(
        self,
        id_token: str,
        app: str | None = DEFAULT_APP,
    ):
        """
        Initialize the sync API client.

        Args:
            id_token: The id_token for authentication
            app: App identifier for requests (None falls back to DEFAULT_APP)
        """
        self._id_token = id_token
        self._app = app or DEFAULT_APP

    def _get_headers(self) -> dict[str, str]:
        """Get the required headers for API requests."""
        return {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "app": self._app,
            "sf-id-token": self._id_token,
        }

    def request(
        self,
        method: str,
        path: str,
        json: dict[str, Any] | None = None,
        params: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Make a synchronous API request."""
        headers = self._get_headers()

        if path.startswith("http"):
            url = path
        elif path.startswith("/"):
            url = f"{API_BASE_URL}{path}"
        else:
            url = f"{API_BASE_URL}/{path}"

        with httpx.Client(timeout=30.0) as client:
            response = client.request(
                method=method,
                url=url,
                headers=headers,
                json=json,
                params=params,
            )
            response.raise_for_status()

            if response.status_code == 204 or not response.content:
                return {}

            return response.json()

    def set_coffee_params(self, serial: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Set coffee parameters (sync version)."""
        path = f"{APPLIANCE_API_BASE}/appliances/{serial}/set-coffeeParams"
        return self.request("POST", path, json=payload)

    def wake(self, serial: str) -> dict[str, Any]:
        """Wake up an appliance (sync version)."""
        return self.set_coffee_params(serial, {"state": "ready"})

    def sleep(self, serial: str) -> dict[str, Any]:
        """Put an appliance to sleep (sync version)."""
        return self.set_coffee_params(serial, {"state": "asleep"})

    def list_appliances(self, auth0_sub: str) -> list[Appliance]:
        """List appliances for a user (sync version)."""
        encoded_sub = quote(auth0_sub, safe="")
        path = f"{USER_API_BASE}/user/{encoded_sub}/appliances"
        response = self.request("GET", path)

        logger.debug("Appliance list response keys: %s", sorted(response))
        if "appliances" not in response:
            logger.warning(
                "Appliance list response has no 'appliances' key, so no appliances "
                "can be read; unexpected response shape: %s",
                redact_dict(response),
            )

        appliances = []
        for item in response.get("appliances", []):
            try:
                appliances.append(Appliance.model_validate(item))
            except Exception:
                pass

        return appliances


def turn_off_wake_schedules(
    existing: list[dict[str, Any]], cron: str | None = None
) -> list[dict[str, Any]] | None:
    """
    Return the schedules with all of them, or the one matching ``cron``, turned off.

    Returns None when there is nothing to turn off: no schedules, or none
    matching ``cron``.
    """
    if not any(cron is None or same_cron(s.get("cron"), cron) for s in existing):
        return None
    return [
        {**s, "on": False} if cron is None or same_cron(s.get("cron"), cron) else dict(s)
        for s in existing
    ]


def same_wake_schedules(a: list[dict[str, Any]], b: list[dict[str, Any]]) -> bool:
    """Whether two schedule lists hold the same schedules in the same on/off state."""

    def key(schedules: list[dict[str, Any]]) -> list[tuple[tuple[str, ...], bool]]:
        return sorted((_cron_key(s.get("cron")), bool(s.get("on"))) for s in schedules)

    return key(a) == key(b)


def _user_appliances_url(auth0_sub: str) -> str:
    """The account's appliance collection that pairing writes to (v1; listing uses v2)."""
    return f"{API_BASE_URL}/user/v1/user/{quote(auth0_sub, safe='')}/appliances"


# The vendor app's limit; it also refuses two schedules for the same time and day.
MAX_WAKE_SCHEDULES = 10
NO_WAKE_SCHEDULES = "none"


def without_wake_schedule(
    existing: list[dict[str, Any]], cron: str
) -> list[dict[str, Any]] | None:
    """Return the schedules without the one matching ``cron``, or None if none matches."""
    kept = [dict(s) for s in existing if not same_cron(s.get("cron"), cron)]
    return kept if len(kept) < len(existing) else None


def _expand_days(field: str) -> str:
    """Write a cron day-of-week field as a sorted list of days, 1 (Monday) to 7."""
    if field in ("*", "?"):
        return "1,2,3,4,5,6,7"
    days: set[int] = set()
    try:
        for part in field.split(","):
            first, _, last = part.partition("-")
            days.update(range(int(first), int(last or first) + 1))
    except ValueError:
        return field
    # 0 is Sunday in classic cron; the appliance counts Sunday as 7.
    return ",".join(str(day) for day in sorted({day or 7 for day in days}))


def wake_cron(hour: int, minute: int, days: list[int] | None = None) -> str:
    """Write a wake schedule's cron. Days are 1 (Monday) to 7; none means every day."""
    day_field = ",".join(str(day) for day in sorted(set(days))) if days else "*"
    return f"{minute} {hour} * * {day_field}"
