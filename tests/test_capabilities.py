"""Tests for models that report state but do not apply commands."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from sagecoffee import RemoteWakeDisabledError, SageCoffeeClient, UnsupportedCommandError
from sagecoffee.capabilities import is_read_only
from sagecoffee.models import Appliance, DeviceState


@pytest.mark.parametrize("model", ["BES985", "SES985", "BES985BSS1BNA1", "ses985"])
def test_oracle_jet_is_read_only(model: str) -> None:
    assert is_read_only(model) is True


@pytest.mark.parametrize("model", ["BES995", "SES995", "BES1010", "", None])
def test_other_models_accept_commands(model: str | None) -> None:
    assert is_read_only(model) is False


@pytest.mark.asyncio
async def test_command_to_a_read_only_model_is_refused_before_it_is_sent() -> None:
    """A Jet accepts the request but never applies it, and the pending value sticks."""
    client = SageCoffeeClient(client_id="test", refresh_token="test")
    client._appliances = [Appliance(serialNumber="JET1", model="BES985")]
    api = AsyncMock()
    client._api_client = api

    with pytest.raises(UnsupportedCommandError, match="BES985"):
        await client.wake()
    with pytest.raises(UnsupportedCommandError):
        await client.set_volume(40)
    with pytest.raises(UnsupportedCommandError):
        await client.set_coffee_params({"state": "ready"})

    api.wake.assert_not_called()
    api.set_volume.assert_not_called()
    api.set_coffee_params.assert_not_called()


@pytest.mark.asyncio
async def test_renaming_a_read_only_model_is_allowed() -> None:
    """The name lives in the cloud account, not on the machine."""
    client = SageCoffeeClient(client_id="test", refresh_token="test")
    client._appliances = [Appliance(serialNumber="JET1", model="BES985")]
    api = AsyncMock()
    client._api_client = api

    await client.set_appliance_name("Kitchen")

    api.set_appliance_name.assert_awaited_once_with("JET1", "Kitchen")


def _client_with_report(reported: dict) -> tuple[SageCoffeeClient, AsyncMock]:
    client = SageCoffeeClient(client_id="test", refresh_token="test")
    client._appliances = [Appliance(serialNumber="ODB1", model="BES995")]
    api = AsyncMock()
    client._api_client = api
    client._ws_client = MagicMock(is_listening=True)
    client._ws_client.get_last_state.return_value = DeviceState(
        raw_data={"reported": reported}, serial_number="ODB1", version=1
    )
    return client, api


@pytest.mark.asyncio
async def test_power_on_is_refused_when_the_machine_says_it_ignores_it() -> None:
    """The cloud would keep the request and switch the machine on some time later."""
    client, api = _client_with_report({"state": "asleep", "pairing": {"remote_wake": False}})

    with pytest.raises(RemoteWakeDisabledError, match="region"):
        await client.wake()
    api.wake.assert_not_called()

    # Switching off still works on such a machine.
    await client.sleep()
    api.sleep.assert_awaited_once_with("ODB1")


@pytest.mark.asyncio
async def test_power_on_is_sent_when_the_report_does_not_mention_remote_wake() -> None:
    """Older models have no such flag; its absence is not a refusal."""
    client, api = _client_with_report({"state": "asleep"})

    await client.wake()

    api.wake.assert_awaited_once_with("ODB1")


@pytest.mark.asyncio
async def test_auto_off_takes_only_the_values_the_machine_keeps() -> None:
    """A BES995 answers 30 by resetting itself to 20, so 30 is never sent."""
    client, api = _client_with_report({"state": "ready"})

    with pytest.raises(ValueError, match="5, 10, 15, 20"):
        await client.set_auto_off_minutes(30)
    api.set_coffee_params.assert_not_called()

    await client.set_auto_off_minutes(15)
    api.set_coffee_params.assert_awaited_once_with("ODB1", {"cfg": {"idle_time": 15}})


@pytest.mark.asyncio
async def test_temperature_unit_is_sent_as_the_machines_number() -> None:
    client, api = _client_with_report({"state": "ready"})

    await client.set_temperature_unit("fahrenheit")

    api.set_coffee_params.assert_awaited_once_with("ODB1", {"cfg": {"temp_unit": 1}})
    with pytest.raises(ValueError, match="celsius, fahrenheit"):
        await client.set_temperature_unit("kelvin")


@pytest.mark.asyncio
async def test_power_on_decides_from_a_fresh_state_not_a_remembered_one() -> None:
    """A state left by an earlier one-off read says nothing about the machine now."""
    client, api = _client_with_report({"pairing": {"remote_wake": False}})
    client._ws_client.is_listening = False
    client.fetch_state = AsyncMock(  # type: ignore[method-assign]
        return_value=DeviceState(
            raw_data={"reported": {"pairing": {"remote_wake": True}}}, serial_number="ODB1"
        )
    )

    await client.wake()

    api.wake.assert_awaited_once_with("ODB1")
