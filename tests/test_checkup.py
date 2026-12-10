"""Tests for the checks behind `sagectl doctor`."""

from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from typer.testing import CliRunner

from sagecoffee.checkup import check_state
from sagecoffee.cli.main import app
from sagecoffee.models import Appliance, DeviceState

WINTER = datetime(2026, 12, 10, tzinfo=UTC)


def state(desired: dict[str, Any] | None = None, **reported: Any) -> DeviceState:
    """A healthy BES995 report, with the given keys replaced."""
    base: dict[str, Any] = {
        "state": "ready",
        "pairing": {"remote_wake": True},
        "cfg": {"default": {"timezone": "Europe/London", "wake_schedule": "none"}},
        "errors": [],
    }
    base.update(reported)
    return DeviceState(
        raw_data={"reported": base, "desired": desired or {}}, serial_number="S", version=1
    )


def problems_at(moment: datetime) -> list[str]:
    """Problems of a machine in Chisinau seen from a computer in Sofia."""
    chisinau = state(cfg={"default": {"timezone": "Europe/Chisinau"}})
    findings = check_state(chisinau, "Europe/Sofia", moment)
    return [f.title for f in findings if f.level == "problem"]


def problems(device_state: DeviceState, zone: str | None = "Europe/London") -> list[str]:
    return [f.title for f in check_state(device_state, zone, WINTER) if f.level == "problem"]


def test_a_healthy_machine_has_no_problems() -> None:
    assert problems(state()) == []


def test_the_check_up_says_how_well_the_model_is_known() -> None:
    def first(model: str) -> tuple[str, str]:
        finding = check_state(state(model=model), "Europe/London", WINTER)[0]
        return finding.level, finding.title

    assert first("BES995") == ("ok", "Model Oracle Dual Boiler (BES995): tested with this library")
    assert first("BES1010") == (
        "note",
        "Model BES1010: known only from what the vendor app offers for it",
    )


def test_remote_power_on_off_is_a_problem() -> None:
    found = problems(state(pairing={"remote_wake": False}))
    assert found == ["Remote power-on is switched off on the machine"]


def test_a_refused_power_on_still_waiting_is_reported() -> None:
    found = problems(
        state(desired={"state": "ready"}, state="asleep", pairing={"remote_wake": False})
    )
    assert "A power-on request is waiting in the cloud" in found


def test_a_machine_off_the_cloud_is_a_problem() -> None:
    assert problems(state(state="offline")) == ["The machine is not connected to the cloud"]


def test_faults_are_named() -> None:
    findings = check_state(state(errors=[{"code": 29120}]), "Europe/London", WINTER)
    assert any(f.level == "problem" and "WaterTankEmpty" in f.detail for f in findings)


def test_a_clock_an_hour_off_is_a_problem() -> None:
    found = problems(state(), zone="Europe/Berlin")
    assert found == ["The machine's clock differs from this computer's"]


def test_another_zone_with_the_same_clock_all_year_is_fine() -> None:
    """Zones that share an offset and the same summer-time dates show the same time."""
    assert problems(state(), zone="Europe/Lisbon") == []


def test_zones_that_agree_today_but_not_in_summer_are_a_problem() -> None:
    reykjavik = state(cfg={"default": {"timezone": "Atlantic/Reykjavik"}})
    assert problems(reykjavik, zone="Europe/London") == [
        "The machine's clock differs from this computer's"
    ]


def test_doctor_prints_the_problems_and_fails() -> None:
    client = MagicMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=None)
    client.list_appliances = AsyncMock(
        return_value=[Appliance(serialNumber="S", model="BES995", name="Kitchen")]
    )
    client.fetch_state = AsyncMock(return_value=state(pairing={"remote_wake": False}))
    with (
        patch("sagecoffee.cli.doctor.require_config"),
        patch("sagecoffee.cli.doctor.SageCoffeeClient.from_config", return_value=client),
    ):
        result = CliRunner().invoke(app, ["doctor"])

    assert result.exit_code == 1, result.output
    assert "Remote power-on is switched off" in result.output
    # The serial number identifies the owner's machine; the check-up is made to be shared.
    assert "Kitchen" in result.output


def test_a_machine_without_the_remote_power_flag_is_not_a_problem() -> None:
    """Older models never report it; the check-up and `wake` must agree that they may wake."""
    assert problems(state(pairing={})) == []


def test_the_clock_answer_does_not_depend_on_the_hour_it_is_asked() -> None:
    """Chisinau and Sofia change on the same nights, one hour apart."""
    during_the_gap = datetime(2027, 3, 28, 0, 30, tzinfo=UTC)
    assert problems_at(during_the_gap) == problems_at(WINTER) == []


def test_doctor_does_not_print_what_an_error_carries() -> None:
    """Errors name the account in their address and the machine in their text."""
    client = MagicMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=None)
    client.list_appliances = AsyncMock(side_effect=TimeoutError("No state received for SERIAL9"))
    with (
        patch("sagecoffee.cli.doctor.require_config"),
        patch("sagecoffee.cli.doctor.SageCoffeeClient.from_config", return_value=client),
    ):
        result = CliRunner().invoke(app, ["doctor"])

    assert result.exit_code == 3
    assert "TimeoutError" in result.output
    assert "SERIAL9" not in result.output
