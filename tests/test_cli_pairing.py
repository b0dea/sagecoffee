"""Tests for the sagectl pair command."""

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from typer.testing import CliRunner

from sagecoffee.ble import ApplianceIdentity
from sagecoffee.cli.main import app
from sagecoffee.cli.pairing import local_timezone
from sagecoffee.models import Appliance

LINK = "https://coffee.sageappliances.com/onboard?n=BES995_1234&u=A1B2C3D4&p=0F1E2D3C"


@pytest.fixture
def client() -> MagicMock:
    """Stand in for a logged-in client; the config store counts as configured."""
    mock = MagicMock()
    mock.__aenter__ = AsyncMock(return_value=mock)
    mock.__aexit__ = AsyncMock(return_value=None)
    mock.pair_appliance = AsyncMock(return_value={})
    mock.list_appliances = AsyncMock(
        return_value=[Appliance(serialNumber="SERIAL1", model="BES995")]
    )
    with (
        patch("sagecoffee.cli.pairing.require_config"),
        patch("sagecoffee.cli.pairing.SageCoffeeClient.from_config", return_value=mock),
    ):
        yield mock


def test_pair_reads_the_serial_over_bluetooth_and_links_it(client: MagicMock) -> None:
    identity = ApplianceIdentity(serial_number="SERIAL1", wifi_mac="AABBCCDDEEFF", wifi_status=7)
    with patch("sagecoffee.cli.pairing.read_identity", AsyncMock(return_value=identity)):
        result = CliRunner().invoke(app, ["pair", LINK, "--timezone", "Europe/London"])

    assert result.exit_code == 0, result.output
    client.pair_appliance.assert_awaited_once_with(
        "SERIAL1", "BES995", "0F1E2D3C", "Europe/London"
    )
    assert "Linked" in result.output
    assert "0F1E2D3C" not in result.output


def test_pair_stops_when_the_appliance_is_not_on_the_cloud(client: MagicMock) -> None:
    """The cloud only knows the code of an appliance that is connected to it."""
    identity = ApplianceIdentity(serial_number="SERIAL1", wifi_mac="AABBCCDDEEFF", wifi_status=6)
    with patch("sagecoffee.cli.pairing.read_identity", AsyncMock(return_value=identity)):
        result = CliRunner().invoke(app, ["pair", LINK, "--timezone", "Europe/London"])

    assert result.exit_code != 0
    assert "not connected to the cloud" in result.output
    client.pair_appliance.assert_not_awaited()


def test_pair_refuses_a_link_that_is_not_a_pairing_code(client: MagicMock) -> None:
    result = CliRunner().invoke(app, ["pair", "https://apps.apple.com/app/id6744199286"])

    assert result.exit_code != 0
    assert "onboard" in result.output
    client.pair_appliance.assert_not_awaited()


def test_time_zone_comes_from_the_system_link(tmp_path: Path) -> None:
    zone = tmp_path / "zoneinfo" / "Europe" / "London"
    zone.parent.mkdir(parents=True)
    zone.touch()

    with (
        patch.dict("os.environ", {}, clear=True),
        patch("sagecoffee.cli.pairing.os.path.realpath", return_value=str(zone)),
    ):
        assert local_timezone() == "Europe/London"


def test_pair_asks_for_the_link_and_accepts_one_a_shell_has_escaped(client: MagicMock) -> None:
    """zsh turns a pasted ?n=…&u=… into \\?n=…\\&u=…, and the link need not be an argument."""
    escaped = LINK.replace("?", "\\?").replace("&", "\\&")

    result = CliRunner().invoke(
        app, ["pair", "--serial", "SERIAL1", "--timezone", "Europe/London"], input=escaped + "\n"
    )

    assert result.exit_code == 0, result.output
    client.pair_appliance.assert_awaited_once_with(
        "SERIAL1", "BES995", "0F1E2D3C", "Europe/London"
    )
    assert "0F1E2D3C" not in result.output
