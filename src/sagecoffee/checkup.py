"""Checks on a machine's reported state: the things that go wrong in practice."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sagecoffee.capabilities import REMOTE_WAKE_OFF_HELP, refuses_remote_wake
from sagecoffee.models import DeviceState
from sagecoffee.profiles import (
    SOURCE_APP,
    SOURCE_REPORTED,
    SOURCE_TESTED,
    SOURCE_UNKNOWN,
    profile_for,
)

LEVEL_OK = "ok"
LEVEL_NOTE = "note"
LEVEL_PROBLEM = "problem"

STATE_OFFLINE = "offline"
STATE_READY = "ready"


@dataclass(frozen=True)
class Finding:
    """One result of the check-up."""

    level: str
    title: str
    detail: str = ""


def same_clock(zone_a: str, zone_b: str, start: datetime) -> bool:
    """Whether two time zones show the same time for the year after ``start``.

    Zones that change their clocks on the same days count as the same even if
    they do it an hour apart.

    Raises ZoneInfoNotFoundError for a name that is not an IANA time zone.
    """
    a, b = ZoneInfo(zone_a), ZoneInfo(zone_b)
    # Compared at noon UTC each day, well away from the night hours clocks
    # change in, so the answer does not depend on the time of day it is asked.
    noon = start.astimezone(UTC).replace(hour=12, minute=0, second=0, microsecond=0)
    moments = (noon + timedelta(days=day) for day in range(0, 366))
    return all(m.astimezone(a).utcoffset() == m.astimezone(b).utcoffset() for m in moments)


def check_state(
    state: DeviceState, local_zone: str | None = None, now: datetime | None = None
) -> list[Finding]:
    """Return what is right and wrong with a machine, from its latest report.

    ``local_zone`` is the time zone the machine should be showing, usually the
    computer's own; without it the clock is not judged.
    """
    findings: list[Finding] = [_check_model(state.reported.get("model"))]

    if state.reported_state == STATE_OFFLINE:
        findings.append(
            Finding(
                LEVEL_PROBLEM,
                "The machine is not connected to the cloud",
                "It reports itself offline: switched off at the wall, out of Wi-Fi range, or "
                "its Wi-Fi was changed. Everything below is its last report before that.",
            )
        )
    else:
        findings.append(Finding(LEVEL_OK, f"Connected, state: {state.reported_state}"))

    if not refuses_remote_wake(state.reported):
        findings.append(Finding(LEVEL_OK, "Remote power-on is allowed"))
    else:
        findings.append(
            Finding(
                LEVEL_PROBLEM,
                "Remote power-on is switched off on the machine",
                f"It can be switched off remotely but ignores a power-on. {REMOTE_WAKE_OFF_HELP}",
            )
        )
        if state.desired_state == STATE_READY and state.reported_state != STATE_READY:
            findings.append(
                Finding(
                    LEVEL_PROBLEM,
                    "A power-on request is waiting in the cloud",
                    "The machine will switch on by itself the moment it accepts remote "
                    "power-on again. Send a power-off to clear the request.",
                )
            )

    findings.append(_check_clock(state.timezone, local_zone, now or datetime.now(UTC)))

    errors = state.errors
    if errors is None:
        findings.append(Finding(LEVEL_NOTE, "The machine sent no fault list"))
    elif errors:
        labels = ", ".join(error.label for error in errors)
        findings.append(Finding(LEVEL_PROBLEM, "The machine reports faults", labels))
    else:
        findings.append(Finding(LEVEL_OK, "No faults"))

    schedules = state.wake_schedule
    if schedules:
        active = sum(1 for schedule in schedules if schedule.get("on"))
        findings.append(
            Finding(LEVEL_OK, f"Wake schedules: {len(schedules)}, of which {active} on")
        )

    if state.firmware:
        versions = ", ".join(f"{name} {version}" for name, version in state.firmware.items())
        findings.append(Finding(LEVEL_NOTE, "Firmware", versions))
    return findings


_MODEL_SUPPORT = {
    SOURCE_TESTED: (LEVEL_OK, "tested with this library"),
    SOURCE_REPORTED: (LEVEL_NOTE, "known from an owner's report, not tested here"),
    SOURCE_APP: (LEVEL_NOTE, "known only from what the vendor app offers for it"),
    SOURCE_UNKNOWN: (LEVEL_NOTE, "not a model this library knows"),
}


def _check_model(model: object) -> Finding:
    profile = profile_for(model if isinstance(model, str) else None)
    level, support = _MODEL_SUPPORT[profile.source]
    label = f"{profile.name} ({profile.code})" if profile.name else profile.code or "unknown"
    detail = profile.notes
    if level != LEVEL_OK:
        detail = f"{detail} A report of what works on it is welcome.".strip()
    return Finding(level, f"Model {label}: {support}", detail)


def _check_clock(machine_zone: str | None, local_zone: str | None, now: datetime) -> Finding:
    if not machine_zone:
        return Finding(LEVEL_NOTE, "The machine reports no time zone")
    if not local_zone:
        return Finding(LEVEL_NOTE, f"The machine's time zone is {machine_zone}")
    try:
        matches = same_clock(machine_zone, local_zone, now)
    except (ZoneInfoNotFoundError, ValueError):
        return Finding(
            LEVEL_NOTE, f"The machine's time zone is {machine_zone}", "It could not be compared."
        )
    if matches:
        return Finding(LEVEL_OK, f"The machine's clock matches this computer's ({machine_zone})")
    return Finding(
        LEVEL_PROBLEM,
        "The machine's clock differs from this computer's",
        f"The machine follows {machine_zone}, this computer {local_zone}. In a region with the "
        "vendor app the machine takes its time zone from the region and ignores one sent "
        "through the cloud, so choose a region that shares your clock, or link the machine "
        "again: the link request carries this computer's time zone.",
    )
