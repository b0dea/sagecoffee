"""What is known about each machine model, and how it is known.

One entry per model. Everything that depends on the model is decided from
here, so supporting another model starts with an entry in PROFILES.
"""

from dataclasses import dataclass

# How a profile's facts were established.
SOURCE_TESTED = "tested"  # tried on a real machine through this library
SOURCE_REPORTED = "reported"  # reported by an owner, not tried here
SOURCE_APP = "app"  # known only from what the vendor app offers for the model
SOURCE_UNKNOWN = "unknown"  # a model nothing is known about


@dataclass(frozen=True)
class MachineProfile:
    """What a model does through the cloud."""

    code: str
    name: str | None
    source: str
    # False for a model that accepts commands but never applies them.
    applies_commands: bool = True
    # What the vendor app offers for the model. These describe the app; a
    # machine may do more, as the BES995's auto-off and temperature unit show.
    app_remote_power: bool = False
    app_live_state: bool = False
    app_maintenance: bool = False
    app_brew_profiles: bool = False
    notes: str = ""


PROFILES: tuple[MachineProfile, ...] = (
    MachineProfile(
        code="BES995",
        name="Oracle Dual Boiler",
        source=SOURCE_TESTED,
        app_remote_power=True,
        app_live_state=True,
        notes=(
            "Power, display and sound settings, auto-off, temperature unit and wake "
            "schedules all tried. Remote power-on depends on the region set on the machine."
        ),
    ),
    MachineProfile(
        code="BES985",
        name="Oracle Jet",
        source=SOURCE_REPORTED,
        applies_commands=False,
        notes=(
            "Reports state, but its Wi-Fi is for firmware updates only: the cloud accepts a "
            "command, the machine never applies it, and the pending value stays in the "
            "appliance's desired state."
        ),
    ),
    MachineProfile(
        code="BAE850",
        name=None,
        source=SOURCE_APP,
        app_remote_power=True,
        app_live_state=True,
    ),
    MachineProfile(
        code="BES1010",
        name=None,
        source=SOURCE_APP,
        app_live_state=True,
        app_maintenance=True,
        app_brew_profiles=True,
        notes="The app offers no remote power for it; whether the machine would obey is not known.",
    ),
)

_BY_CODE = {profile.code: profile for profile in PROFILES}


def model_code(model: str | None) -> str | None:
    """Reduce a model or item number to its code: "SES995BSS" and "bes995" give "BES995".

    Sage-branded machines carry an S where Breville's carry a B.
    """
    if not model:
        return None
    text = model.strip().upper()
    if len(text) > 1 and text[0] == "S" and text[1:3].isalpha():
        text = "B" + text[1:]
    # The longest known code first, so "BES1010" is not read as a shorter one.
    for code in sorted(_BY_CODE, key=len, reverse=True):
        if text.startswith(code):
            return code
    return text


def profile_for(model: str | None) -> MachineProfile:
    """Return what is known about a model. An unknown one is assumed to apply commands."""
    code = model_code(model)
    if code in _BY_CODE:
        return _BY_CODE[code]
    return MachineProfile(code=code or "", name=None, source=SOURCE_UNKNOWN)
