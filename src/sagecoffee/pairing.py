"""Linking an appliance to an account, as the vendor app does it.

The appliance shows a QR code (Settings > Connectivity > Connect to app). It is a
link carrying the appliance's Bluetooth name, the id of this pairing session and
the session's code. While the code is on screen the appliance advertises the
session id over Bluetooth, and the cloud accepts the code together with the
serial number. Both values change every time the screen is opened.
"""

import re
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlsplit

ONBOARDING_PATH = "/onboard"

# "BES995_1234": the model, then four digits. Same pattern as the vendor app.
_BLUETOOTH_NAME = re.compile(r"^([A-Z]+[0-9]+)_\d{4}$")


@dataclass(frozen=True)
class OnboardingLink:
    """The values of an appliance's pairing QR code."""

    bluetooth_name: str
    unique_device_id: str
    # As good as a password while the screen is showing: kept out of repr.
    pairing_session_id: str = field(repr=False)
    model: str


def parse_onboarding_link(url: str) -> OnboardingLink:
    """
    Read a pairing link such as ``https://coffee.sageappliances.com/onboard?n=…&u=…&p=…``.

    Raises:
        ValueError: If it is not an onboarding link or its name carries no model
    """
    parts = urlsplit(url)
    query = parse_qs(parts.query)
    values = [query.get(key, [""])[0] for key in ("n", "u", "p")]
    if parts.path.rstrip("/") != ONBOARDING_PATH or not all(values):
        raise ValueError(
            "Not an appliance onboarding link: expected …/onboard with n, u and p values"
        )
    name, unique_device_id, pairing_session_id = values

    match = _BLUETOOTH_NAME.match(name)
    if match is None:
        raise ValueError(f"The onboarding link's name {name!r} does not carry a model")
    return OnboardingLink(
        bluetooth_name=name,
        unique_device_id=unique_device_id,
        pairing_session_id=pairing_session_id,
        model=match.group(1),
    )


def advertises_session(manufacturer_data: dict[int, bytes], unique_device_id: str) -> bool:
    """Whether a Bluetooth advertisement belongs to the pairing session with this id."""
    try:
        session = bytes.fromhex(unique_device_id)
    except ValueError:
        return False
    return any(value.endswith(session) for value in manufacturer_data.values())
