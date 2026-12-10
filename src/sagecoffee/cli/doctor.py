"""`sagectl doctor`: check the account's machines for the things that go wrong in practice."""

import asyncio
from typing import Annotated

import httpx
import typer
from rich import print as rprint

from sagecoffee.checkup import LEVEL_OK, LEVEL_PROBLEM, check_state
from sagecoffee.cli.main import (
    EXIT_NETWORK_FAILURE,
    app,
    get_store,
    require_config,
    setup_debug_logging,
)
from sagecoffee.cli.pairing import local_timezone
from sagecoffee.client import SageCoffeeClient

EXIT_PROBLEMS_FOUND = 1

_MARKS = {LEVEL_OK: "[green]ok[/green]     ", LEVEL_PROBLEM: "[red]problem[/red]"}
_NOTE_MARK = "[cyan]note[/cyan]   "


@app.command()
def doctor(
    debug: Annotated[bool, typer.Option("--debug", help="Enable debug logging")] = False,
) -> None:
    """
    Check each linked appliance: connection, remote power-on, clock, faults.

    Prints no serial numbers, so the output can be shared when asking for help.
    Exits with 1 if a problem was found.
    """
    setup_debug_logging(debug, False, False)
    store = get_store()
    require_config(store)

    async def _run() -> int:
        problems = 0
        async with SageCoffeeClient.from_config(store) as client:
            appliances = await client.list_appliances()
            if not appliances:
                rprint(
                    "[red]problem[/red] No appliance is linked to this account. "
                    "Link one with the vendor app or `sagectl pair`, and check the brand "
                    "(`--app`) matches the one the account was made with."
                )
                return 1
            for number, appliance in enumerate(appliances, start=1):
                # Some machines are named after their serial number.
                name = appliance.name if appliance.name != appliance.serial_number else None
                rprint(f"\n[bold]{name or f'Appliance {number}'}[/bold] ({appliance.model})")
                state = await client.fetch_state(appliance.serial_number)
                for finding in check_state(state, local_timezone()):
                    rprint(f"  {_MARKS.get(finding.level, _NOTE_MARK)} {finding.title}")
                    if finding.detail:
                        rprint(f"            {finding.detail}")
                    problems += finding.level == LEVEL_PROBLEM
        return problems

    try:
        problems = asyncio.run(_run())
    except httpx.HTTPStatusError as err:
        # The request's address holds the account id, so it is not printed.
        rprint(f"[red]Error:[/red] The cloud answered HTTP {err.response.status_code}.")
        raise typer.Exit(EXIT_NETWORK_FAILURE)
    except Exception as err:
        # The message may name a serial number; the type alone says enough here.
        rprint(
            f"[red]Error:[/red] {type(err).__name__}. Run with --debug for details, "
            "and keep that output to yourself."
        )
        raise typer.Exit(EXIT_NETWORK_FAILURE)
    if problems:
        raise typer.Exit(EXIT_PROBLEMS_FOUND)
