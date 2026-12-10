"""Tests for how state reports are ordered and merged."""

from typing import Any
from unittest.mock import AsyncMock

import pytest

from sagecoffee.ws_client import BrevilleWsClient
from tests.mocks.ws_mock import MockWebSocket

SERIAL = "ABC123"


def report(version: int | None, **reported: Any) -> dict[str, Any]:
    message: dict[str, Any] = {
        "serialNumber": SERIAL,
        "messageType": "stateReport",
        "data": {"reported": reported},
    }
    if version is not None:
        message["version"] = version
    return message


def change(**reported: Any) -> dict[str, Any]:
    return {
        "serialNumber": SERIAL,
        "messageType": "changeReport",
        "data": {"reported": reported},
    }


async def states_from(messages: list[dict[str, Any]]) -> list[Any]:
    client = BrevilleWsClient(get_id_token=AsyncMock(return_value="test_id_token"))
    client._ws = MockWebSocket(messages)
    return [state async for state in client.listen_states(auto_reconnect=False)]


@pytest.mark.asyncio
async def test_late_report_does_not_roll_the_state_back() -> None:
    """Seen on an Oracle Jet: version 2958 arrived after 2959."""
    states = await states_from(
        [report(2959, grind={"size_setting": 20}), report(2958, grind={"size_setting": 16})]
    )

    assert [s.grind_size for s in states] == [20]


@pytest.mark.asyncio
async def test_much_lower_version_is_a_new_shadow() -> None:
    """After re-pairing the version starts again, so the report is current."""
    states = await states_from([report(2959, state="ready"), report(3, state="asleep")])

    assert [s.reported_state for s in states] == ["ready", "asleep"]


@pytest.mark.asyncio
async def test_reports_without_version_are_all_accepted() -> None:
    states = await states_from([report(None, state="warming"), report(None, state="ready")])

    assert [s.reported_state for s in states] == ["warming", "ready"]


@pytest.mark.asyncio
async def test_change_report_is_merged_into_the_last_state() -> None:
    states = await states_from(
        [
            report(
                7,
                state="warming",
                boiler=[{"id": 0, "cur_temp": 80}, {"id": 1, "cur_temp": 60}],
                cfg={"default": {"vol": 50, "theme": "dark"}},
            ),
            change(state="ready", cfg={"default": {"vol": 30}}),
        ]
    )

    merged = states[-1]
    assert len(states) == 2
    assert merged.reported_state == "ready"
    assert merged.cfg_default == {"vol": 30, "theme": "dark"}
    assert [b.current_temp for b in merged.boiler_temps] == [80, 60]
    assert merged.version == 7
    # The first state is the object already handed to the caller: it must not change.
    assert states[0].reported_state == "warming"


@pytest.mark.asyncio
async def test_change_report_before_any_state_is_dropped() -> None:
    """A fragment alone would read as a machine with most values missing."""
    assert await states_from([change(state="ready")]) == []


@pytest.mark.asyncio
async def test_change_report_older_than_the_held_state_is_dropped() -> None:
    late = change(state="warming")
    late["version"] = 8
    states = await states_from([report(10, state="ready"), late])

    assert [s.reported_state for s in states] == ["ready"]


@pytest.mark.asyncio
async def test_null_in_a_change_report_removes_the_key() -> None:
    """The cloud is an AWS IoT shadow, where null deletes a key."""
    states = await states_from(
        [report(7, state="ready", grind={"size_setting": 19}), change(grind=None)]
    )

    assert states[-1].grind_size is None
    assert states[-1].reported_state == "ready"


@pytest.mark.asyncio
async def test_low_versions_that_keep_coming_are_a_new_shadow() -> None:
    """Re-pairing while the old version is still low restarts it inside the window."""
    states = await states_from(
        [
            report(60, state="ready"),
            report(1, state="asleep"),
            report(2, state="warming"),
            report(3, state="ready"),
            report(4, state="asleep"),
        ]
    )

    assert [s.version for s in states] == [60, 3, 4]


@pytest.mark.asyncio
async def test_failing_raw_message_callback_does_not_stop_the_stream() -> None:
    """Otherwise the stream would reconnect, and refresh the token, on every message."""

    def broken(message: dict[str, Any]) -> None:
        raise RuntimeError("caller bug")

    client = BrevilleWsClient(
        get_id_token=AsyncMock(return_value="test_id_token"), on_raw_message=broken
    )
    client._ws = MockWebSocket([report(1, state="warming"), report(2, state="ready")])

    states = [state async for state in client.listen_states(auto_reconnect=False)]

    assert [s.reported_state for s in states] == ["warming", "ready"]


@pytest.mark.asyncio
async def test_tail_state_can_leave_reconnecting_to_the_caller() -> None:
    """A caller that shows the connection state needs to see the stream end."""
    from sagecoffee import SageCoffeeClient
    from sagecoffee.models import Appliance

    client = SageCoffeeClient(client_id="test", refresh_token="test")
    client._appliances = [Appliance(serialNumber=SERIAL, model="BES995")]
    ws = BrevilleWsClient(get_id_token=AsyncMock(return_value="test_id_token"))

    async def connect() -> None:
        ws._ws = MockWebSocket([report(1, state="ready")])

    ws.connect = connect  # type: ignore[method-assign]
    ws._reconnect_with_backoff = AsyncMock(side_effect=AssertionError("reconnected"))  # type: ignore[method-assign]
    client._ws_client = ws

    states = [s async for s in client.tail_state(serial=SERIAL, auto_reconnect=False)]

    assert [s.reported_state for s in states] == ["ready"]
