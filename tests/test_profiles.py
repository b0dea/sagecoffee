"""Tests for the per-model table."""

import pytest

from sagecoffee.profiles import (
    PROFILES,
    SOURCE_TESTED,
    SOURCE_UNKNOWN,
    model_code,
    profile_for,
)


@pytest.mark.parametrize(
    ("model", "code"),
    [
        ("BES995", "BES995"),
        ("bes995", "BES995"),
        # A Sage-branded machine's item number.
        ("SES995BSS", "BES995"),
        ("SES985", "BES985"),
        ("BES1010BSS", "BES1010"),
        ("XYZ123", "XYZ123"),
        ("", None),
        (None, None),
    ],
)
def test_a_model_or_item_number_is_reduced_to_its_code(model: str | None, code: str | None) -> None:
    assert model_code(model) == code


def test_the_tested_model_is_marked_as_such() -> None:
    profile = profile_for("SES995")
    assert (profile.name, profile.source) == ("Oracle Dual Boiler", SOURCE_TESTED)
    assert profile.applies_commands


def test_an_unknown_model_is_assumed_to_work() -> None:
    """Refusing commands to a model nobody has tried would lock its owner out for nothing."""
    profile = profile_for("BES2000")
    assert profile.source == SOURCE_UNKNOWN
    assert profile.applies_commands


def test_every_profile_says_where_its_facts_come_from() -> None:
    assert all(profile.source != SOURCE_UNKNOWN for profile in PROFILES)
    assert len({profile.code for profile in PROFILES}) == len(PROFILES)
