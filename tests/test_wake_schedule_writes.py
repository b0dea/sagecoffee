"""Tests for changing wake schedules through the client."""

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from sagecoffee import SageCoffeeClient
from sagecoffee.http_api import BrevilleApiClient, same_cron
from sagecoffee.models import Appliance, DeviceState
from sagecoffee.ws_client import BrevilleWsClient
from tests.mocks.ws_mock import MockWebSocket

SERIAL = "ABC123"
WEEKDAYS = {"cron": "0 7 * * 1-5", "on": True}
WEEKEND = {"cron": "0 9 * * 6,7", "on": True}
FROM_APP = {"cron": "30 5 * * 1", "on": True}


def state(schedules: list[dict[str, Any]]) -> DeviceState:
    return DeviceState(
        raw_data={"reported": {"cfg": {"default": {"wake_schedule": schedules}}}},
        serial_number=SERIAL,
    )


class Machine:
    """A client whose appliance reports whatever ``reported`` holds."""

    def __init__(self, reported: list[dict[str, Any]]) -> None:
        self.reported = reported
        self.client = SageCoffeeClient(client_id="test", refresh_token="test")
        self.client._appliances = [Appliance(serialNumber=SERIAL, model="BES995")]
        self.client.get_last_state = lambda serial=None: state(self.reported)  # type: ignore[method-assign]
        self.client._ws_client = MagicMock(is_listening=True)
        self.api = AsyncMock()

        async def slow_write(*args: Any) -> dict[str, Any]:
            await asyncio.sleep(0)
            return {}

        self.api.set_wake_schedule.side_effect = slow_write
        self.client._api_client = self.api

    def merged_into(self) -> list[list[dict[str, Any]]]:
        """The existing schedules each write was merged into."""
        return [call.args[3] for call in self.api.set_wake_schedule.await_args_list]


@pytest.mark.asyncio
async def test_two_changes_in_a_row_both_survive() -> None:
    """The machine reports a write seconds later, so the second must not start from the old list."""
    machine = Machine(reported=[])

    await asyncio.gather(
        machine.client.set_wake_schedule(WEEKDAYS["cron"]),
        machine.client.set_wake_schedule(WEEKEND["cron"]),
    )

    assert machine.merged_into() == [[], [WEEKDAYS]]


@pytest.mark.asyncio
async def test_change_made_in_the_app_after_our_write_is_kept() -> None:
    machine = Machine(reported=[])
    await machine.client.set_wake_schedule(WEEKDAYS["cron"])

    machine.reported = [WEEKDAYS]
    await machine.client.get_wake_schedule()
    machine.reported = [WEEKDAYS, FROM_APP]
    await machine.client.set_wake_schedule(WEEKEND["cron"])

    assert machine.merged_into()[-1] == [WEEKDAYS, FROM_APP]


@pytest.mark.asyncio
async def test_disable_starts_from_what_was_just_written() -> None:
    machine = Machine(reported=[])
    await machine.client.set_wake_schedule(WEEKDAYS["cron"])

    await machine.client.disable_wake_schedule()

    machine.api.disable_wake_schedule.assert_awaited_once_with(SERIAL, [WEEKDAYS], None)


@pytest.mark.asyncio
async def test_disabling_a_schedule_that_does_not_exist_sends_nothing() -> None:
    api = BrevilleApiClient(get_id_token=AsyncMock(return_value="token"))
    api.set_coffee_params = AsyncMock()  # type: ignore[method-assign]

    assert await api.disable_wake_schedule(SERIAL, [WEEKDAYS], cron="15 4 * * 2") is None
    api.set_coffee_params.assert_not_awaited()


@pytest.mark.asyncio
async def test_state_is_read_again_when_no_stream_is_running() -> None:
    """A state cached by an earlier one-off read says nothing about the machine now."""
    client = SageCoffeeClient(client_id="test", refresh_token="test")
    client._appliances = [Appliance(serialNumber=SERIAL, model="BES995")]
    ws = BrevilleWsClient(get_id_token=AsyncMock(return_value="token"))
    ws._state_cache[SERIAL] = state([])
    fresh = {
        "serialNumber": SERIAL,
        "messageType": "stateReport",
        "data": {"reported": {"cfg": {"default": {"wake_schedule": [WEEKDAYS]}}}},
    }

    async def connect() -> None:
        ws._ws = MockWebSocket([fresh])

    ws.connect = connect  # type: ignore[method-assign]
    client._ws_client = ws

    assert await client.get_wake_schedule() == [WEEKDAYS]


@pytest.mark.asyncio
async def test_removing_one_schedule_keeps_the_others() -> None:
    machine = Machine(reported=[WEEKDAYS, FROM_APP])

    await machine.client.remove_wake_schedule("00 7 * * 1-5")

    machine.api.set_wake_schedules.assert_awaited_once_with(SERIAL, [FROM_APP])


@pytest.mark.asyncio
async def test_removing_every_schedule_writes_an_empty_list() -> None:
    machine = Machine(reported=[WEEKDAYS, FROM_APP])

    await machine.client.remove_wake_schedule()

    machine.api.set_wake_schedules.assert_awaited_once_with(SERIAL, [])


@pytest.mark.asyncio
async def test_removing_a_schedule_that_is_not_there_sends_nothing() -> None:
    machine = Machine(reported=[WEEKDAYS])

    assert await machine.client.remove_wake_schedule("15 3 * * *") is None

    machine.api.set_wake_schedules.assert_not_awaited()


@pytest.mark.parametrize(
    ("ours", "from_app"),
    [
        ("0 7 * * 1,2,3,4,5", "00 7 * * 1-5"),
        ("30 6 * * *", "30 6 * * 1-7"),
        ("0 9 * * 6,7", "00 9 * * 6-7"),
        ("0 9 * * 0", "0 9 * * 7"),
    ],
)
def test_the_same_days_written_differently_are_one_schedule(ours: str, from_app: str) -> None:
    """Otherwise changing a schedule made in the app adds a second one beside it."""
    assert same_cron(ours, from_app)


def test_different_days_are_different_schedules() -> None:
    assert not same_cron("0 7 * * 1-5", "0 7 * * 1-6")
