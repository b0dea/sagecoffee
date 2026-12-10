"""`sagectl pair` and `sagectl unpair`: link an appliance to the account without the vendor app."""

import asyncio
import os
from typing import Annotated

import httpx
import typer
from rich import print as rprint

from sagecoffee.ble import BluetoothError, read_identity
from sagecoffee.cli.main import (
    EXIT_CONFIG_MISSING,
    EXIT_NETWORK_FAILURE,
    app,
    get_store,
    require_config,
    setup_debug_logging,
)
from sagecoffee.client import SageCoffeeClient
from sagecoffee.pairing import parse_onboarding_link


def local_timezone() -> str | None:
    """This computer's IANA time zone (e.g. "Europe/London"), if it can be told."""
    from_env = os.environ.get("TZ", "")
    if "/" in from_env:
        return from_env.lstrip(":")
    try:
        target = os.path.realpath("/etc/localtime")
    except OSError:
        return None
    _, found, name = target.partition("zoneinfo/")
    return name if found else None


def _explain(err: httpx.HTTPStatusError) -> str:
    return f"HTTP {err.response.status_code}: {err.response.text.strip()[:300] or '(no body)'}"


@app.command()
def pair(
    link: Annotated[
        str | None,
        typer.Argument(
            help="The link in the appliance's QR code "
            "(Settings > Connectivity > Connect to app). Leave it out to be asked for it."
        ),
    ] = None,
    serial: Annotated[
        str | None,
        typer.Option("--serial", "-s", help="Serial number, to skip reading it over Bluetooth"),
    ] = None,
    timezone: Annotated[
        str | None,
        typer.Option(
            "--timezone", help="IANA time zone for the appliance [default: this computer's]"
        ),
    ] = None,
    debug: Annotated[
        bool,
        typer.Option("--debug", help="Enable debug logging"),
    ] = False,
) -> None:
    """
    Link an appliance to your account, as the vendor app does.

    Open the QR code screen on the appliance, copy the link out of the code,
    and run this while the screen is still showing: the code in the link stops
    working when the screen closes. The appliance must already be on Wi-Fi.
    """
    setup_debug_logging(debug, False, False)
    store = get_store()
    require_config(store)

    if link is None:
        # Asked for here so the link never has to be part of a shell command:
        # shells escape its ? and &, and command guards may refuse the paste.
        link = typer.prompt("Paste the link from the QR code (it is not shown)", hide_input=True)

    try:
        # A shell that escaped the pasted link leaves backslashes in it.
        onboarding = parse_onboarding_link(link.strip().replace("\\", ""))
    except ValueError as err:
        rprint(f"[red]Error:[/red] {err}")
        raise typer.Exit(EXIT_CONFIG_MISSING)

    zone = timezone or local_timezone()
    if not zone:
        rprint("[red]Error:[/red] Could not tell this computer's time zone; pass --timezone")
        raise typer.Exit(EXIT_CONFIG_MISSING)

    async def _run() -> None:
        serial_number = serial
        if serial_number is None:
            rprint(f"[cyan]Looking for {onboarding.bluetooth_name} over Bluetooth...[/cyan]")
            identity = await read_identity(onboarding)
            rprint(f"Found it: serial {identity.serial_number}, {identity.wifi_status_name}.")
            if not identity.is_cloud_connected:
                raise BluetoothError(
                    "The appliance is not connected to the cloud yet. Connect it to Wi-Fi "
                    "from its own screen, wait for it to finish, then scan a new QR code."
                )
            serial_number = identity.serial_number

        async with SageCoffeeClient.from_config(store) as client:
            rprint(f"[cyan]Linking {onboarding.model} {serial_number} to your account...[/cyan]")
            await client.pair_appliance(
                serial_number, onboarding.model, onboarding.pairing_session_id, zone
            )
            paired = [a for a in await client.list_appliances() if a.serial_number == serial_number]
            if paired:
                rprint(f"[green]Linked.[/green] {paired[0].model} is now on your account.")
            else:
                rprint(
                    "[yellow]The request was accepted, but the appliance is not in your "
                    "account's list yet.[/yellow] Run `sagectl appliances` in a moment."
                )

    try:
        asyncio.run(_run())
    except BluetoothError as err:
        rprint(f"[red]Error:[/red] {err}")
        raise typer.Exit(EXIT_NETWORK_FAILURE)
    except httpx.HTTPStatusError as err:
        rprint(f"[red]The cloud refused the pairing.[/red] {_explain(err)}")
        rprint("The code in the link only works while that QR code is on the screen.")
        raise typer.Exit(EXIT_NETWORK_FAILURE)
    except Exception as err:
        rprint(f"[red]Error:[/red] {err}")
        raise typer.Exit(EXIT_NETWORK_FAILURE)


@app.command()
def unpair(
    serial: Annotated[str, typer.Argument(help="Serial number of the appliance to remove")],
    debug: Annotated[
        bool,
        typer.Option("--debug", help="Enable debug logging"),
    ] = False,
) -> None:
    """Remove an appliance from your account."""
    setup_debug_logging(debug, False, False)
    store = get_store()
    require_config(store)

    async def _run() -> None:
        async with SageCoffeeClient.from_config(store) as client:
            await client.unpair_appliance(serial)

    try:
        asyncio.run(_run())
    except httpx.HTTPStatusError as err:
        rprint(f"[red]The cloud refused.[/red] {_explain(err)}")
        raise typer.Exit(EXIT_NETWORK_FAILURE)
    except Exception as err:
        rprint(f"[red]Error:[/red] {err}")
        raise typer.Exit(EXIT_NETWORK_FAILURE)
    rprint(f"[green]Removed[/green] {serial} from your account.")
