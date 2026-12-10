"""More `sagectl set` commands: auto-off, temperature unit, removing wake schedules."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Annotated

import typer
from rich import print as rprint

from sagecoffee.cli.main import (
    EXIT_NETWORK_FAILURE,
    get_store,
    require_config,
    set_app,
    setup_debug_logging,
)
from sagecoffee.client import AUTO_OFF_MINUTES, SageCoffeeClient

_AUTO_OFF_CHOICES = ", ".join(str(minutes) for minutes in AUTO_OFF_MINUTES)

Serial = Annotated[
    str | None, typer.Option("--serial", "-s", help="Appliance serial number")
]
Debug = Annotated[bool, typer.Option("--debug", help="Enable debug logging")]


def _run(debug: bool, action: Callable[[SageCoffeeClient], Awaitable[str]]) -> None:
    """Run one action with a logged-in client and print the line it returns."""
    setup_debug_logging(debug, False, False)
    store = get_store()
    require_config(store)

    async def run() -> str:
        async with SageCoffeeClient.from_config(store) as client:
            return await action(client)

    try:
        rprint(asyncio.run(run()))
    except Exception as err:
        rprint(f"[red]Error:[/red] {err}")
        raise typer.Exit(EXIT_NETWORK_FAILURE)


@set_app.command("auto-off")
def set_auto_off(
    minutes: Annotated[
        int,
        typer.Option(
            "--minutes",
            "-m",
            help=f"Minutes untouched before it switches off: {_AUTO_OFF_CHOICES}",
            prompt=True,
        ),
    ],
    serial: Serial = None,
    debug: Debug = False,
) -> None:
    """Set how long the appliance waits before switching itself off."""

    async def action(client: SageCoffeeClient) -> str:
        await client.set_auto_off_minutes(minutes, serial)
        return f"[green]Auto-off set to {minutes} minutes.[/green]"

    _run(debug, action)


@set_app.command("temp-unit")
def set_temp_unit(
    unit: Annotated[
        str, typer.Option("--unit", "-u", help="celsius or fahrenheit", prompt=True)
    ],
    serial: Serial = None,
    debug: Debug = False,
) -> None:
    """Set the temperature unit shown on the appliance's screen."""
    choice = unit.strip().lower()

    async def action(client: SageCoffeeClient) -> str:
        await client.set_temperature_unit(choice, serial)
        return f"[green]Temperature unit set to {choice}.[/green]"

    _run(debug, action)


@set_app.command("wake-schedule-remove")
def remove_wake_schedule(
    cron: Annotated[
        str | None,
        typer.Option("--cron", "-c", help="The schedule to delete, e.g. '30 6 * * 1-5'"),
    ] = None,
    everything: Annotated[
        bool, typer.Option("--all", help="Delete every wake schedule")
    ] = False,
    serial: Serial = None,
    debug: Debug = False,
) -> None:
    """Delete one wake schedule, or all of them. `set wake-schedule --disable` keeps them."""
    if bool(cron) == everything:
        rprint("[red]Error:[/red] Give either --cron or --all.")
        raise typer.Exit(1)

    async def action(client: SageCoffeeClient) -> str:
        if await client.remove_wake_schedule(cron, serial) is None:
            return "[yellow]No such wake schedule.[/yellow]"
        return f"[green]Removed {cron or 'every wake schedule'}.[/green]"

    _run(debug, action)
