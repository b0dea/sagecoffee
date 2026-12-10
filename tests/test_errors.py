"""Tests for the appliance error list."""

from typing import Any

import pytest

from sagecoffee.errors import ApplianceError, parse_errors
from sagecoffee.models import DeviceState


def state_with(errors: Any) -> DeviceState:
    return DeviceState(raw_data={"reported": {"errors": errors}}, serial_number="ABC123")


def test_code_objects_as_sent_by_a_bes995() -> None:
    """A BES995 with its tank removed reports {"errors": [{"code": 29120}]}."""
    assert state_with([{"code": 29120}]).errors == [
        ApplianceError(code=29120, name="WaterTankEmpty")
    ]


@pytest.mark.parametrize(
    ("entry", "expected"),
    [
        ({"code": "31102"}, ApplianceError(code=31102, name="LowWaterLevel")),
        ({"code": 99999}, ApplianceError(code=99999, name=None)),
        ("WaterTankEmpty", ApplianceError(code=29120, name="WaterTankEmpty")),
        ("SomethingNew", ApplianceError(code=None, name="SomethingNew")),
    ],
)
def test_entry_forms(entry: Any, expected: ApplianceError) -> None:
    assert parse_errors([entry]) == [expected]


@pytest.mark.parametrize(
    "entry", [None, {}, {"code": None}, {"code": True}, {"code": 1.5}, [], 31102, "31102"]
)
def test_unreadable_entry_is_kept_without_code_or_name(entry: Any) -> None:
    """Dropping it would make a list with an unknown fault look clear."""
    assert parse_errors([entry]) == [ApplianceError(code=None, name=None)]


@pytest.mark.parametrize("raw", [None, {}, "[]", 5])
def test_missing_list_is_not_an_empty_list(raw: Any) -> None:
    assert parse_errors(raw) is None
    assert state_with(raw).errors is None


def test_no_errors() -> None:
    assert state_with([]).errors == []


def test_label() -> None:
    assert ApplianceError(code=29120, name="WaterTankEmpty").label == "WaterTankEmpty"
    assert ApplianceError(code=99999, name=None).label == "99999"
    assert ApplianceError(code=None, name=None).label == "unknown"
