"""What a machine will and will not do through the cloud."""

from sagecoffee.profiles import profile_for


class UnsupportedCommandError(Exception):
    """The appliance's model does not apply commands sent through the cloud."""


def is_read_only(model: str | None) -> bool:
    """Whether the model reports state but ignores commands. Unknown models are not."""
    return not profile_for(model).applies_commands


# Said wherever a machine with remote power-on off is explained.
REMOTE_WAKE_OFF_HELP = (
    "On an Oracle Dual Boiler remote power-on follows the region chosen on the machine: "
    "choose one where the vendor app is offered."
)


class RemoteWakeDisabledError(Exception):
    """The appliance reports that it will not switch on from the cloud."""

    def __init__(self) -> None:
        super().__init__(
            "The appliance reports remote power-on as switched off, so it would ignore this, "
            "and the cloud would keep the request and apply it whenever remote power-on "
            f"returns. {REMOTE_WAKE_OFF_HELP}"
        )


def refuses_remote_wake(reported: dict[str, object]) -> bool:
    """Whether a state report says outright that remote power-on is off.

    A report that does not mention it counts as allowing it: older models have
    no such flag. This is the one place that rule is written.
    """
    pairing = reported.get("pairing")
    return isinstance(pairing, dict) and pairing.get("remote_wake") is False
