"""Appliance faults, as reported in the ``errors`` list of the state."""

from dataclasses import dataclass
from typing import Any

ERROR_WATER_TANK_EMPTY = 29120
ERROR_LOW_WATER_LEVEL = 31102

# Names the vendor app (1.33.0) uses for the codes.
# 29120 was seen on a BES995 with its tank removed; the others come from the app
# and have not been seen on a machine. The table is shared with the vendor's
# cooking appliances, so some names (DoorOpen, TippedOver) cannot occur on a
# coffee machine.
ERROR_NAMES: dict[int, str] = {
    ERROR_WATER_TANK_EMPTY: "WaterTankEmpty",
    ERROR_LOW_WATER_LEVEL: "LowWaterLevel",
    11202: "HeaterThermistorFailure",
    11203: "MainNtcShort",
    11210: "BathThermistorFailure",
    11220: "GroupHeadNtcOpen",
    11221: "GroupHeadNtcShort",
    11230: "SteamWandNtcOpen",
    11231: "SteamWandNtcShort",
    14101: "SteamBoilerLow",
    16101: "GrinderMotorOverheat",
    16102: "BadMotor",
    16103: "StuckMotor",
    16104: "GrinderMotorOverCurrent",
    16112: "GroupHeadHeaterFailShort",
    16114: "AugerOverCurrent",
    16115: "AugerLowCurrent",
    17101: "NoZeroCross",
    22101: "HeaterBroken",
    22102: "Efast",
    29101: "DoorOpen",
    29102: "TippedOver",
    29104: "FirmwareCrash",
    30101: "PressureSensorComms",
    30102: "OverPressure",
    30104: "NoFlow",
    31101: "WaterLeakage",
    31103: "CurrentLeakage",
}
_ERROR_CODES = {name: code for code, name in ERROR_NAMES.items()}

LOW_WATER_CODES = frozenset({ERROR_WATER_TANK_EMPTY, ERROR_LOW_WATER_LEVEL})


@dataclass(frozen=True)
class ApplianceError:
    """One reported fault. Both fields are None for an entry that can't be read."""

    code: int | None
    name: str | None

    @property
    def readable(self) -> bool:
        """Whether the entry could be read. An unreadable one may be any fault."""
        return self.code is not None or self.name is not None

    @property
    def label(self) -> str:
        """The name if known, else the code."""
        if self.name:
            return self.name
        return str(self.code) if self.code is not None else "unknown"


def _parse_entry(entry: Any) -> ApplianceError:
    if isinstance(entry, str) and not entry.isdecimal():
        return ApplianceError(code=_ERROR_CODES.get(entry), name=entry or None)
    code = entry.get("code") if isinstance(entry, dict) else None
    if isinstance(code, str) and code.isascii() and code.isdecimal():
        code = int(code)
    # bool is an int subclass, and True is not a fault code.
    if type(code) is not int:
        return ApplianceError(code=None, name=None)
    return ApplianceError(code=code, name=ERROR_NAMES.get(code))


def parse_errors(raw: Any) -> list[ApplianceError] | None:
    """
    Parse the reported ``errors`` value.

    Returns None when the appliance sent no list, which is different from an
    empty list: only an empty list says there are no faults.
    """
    if not isinstance(raw, list):
        return None
    return [_parse_entry(entry) for entry in raw]
