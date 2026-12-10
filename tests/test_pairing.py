"""Tests for linking an appliance to the account."""

import json
from unittest.mock import AsyncMock

import httpx
import pytest

from sagecoffee import SageCoffeeClient
from sagecoffee.http_api import BrevilleApiClient
from sagecoffee.models import Appliance
from sagecoffee.pairing import advertises_session, parse_onboarding_link

LINK = "https://coffee.sageappliances.com/onboard?n=BES995_1234&u=A1B2C3D4&p=0F1E2D3C"


def test_onboarding_link_carries_name_session_and_code() -> None:
    link = parse_onboarding_link(LINK)

    assert link.bluetooth_name == "BES995_1234"
    assert link.unique_device_id == "A1B2C3D4"
    assert link.pairing_session_id == "0F1E2D3C"
    assert link.model == "BES995"


def test_breville_host_is_accepted() -> None:
    link = parse_onboarding_link("https://coffee.breville.com/onboard?n=BES995_0001&u=AA&p=BB")

    assert link.model == "BES995"


@pytest.mark.parametrize(
    "url",
    [
        "https://coffee.sageappliances.com/support?n=BES995_1234&u=AA&p=BB",
        "https://coffee.sageappliances.com/onboard?n=BES995_1234&u=AA",
        "https://coffee.sageappliances.com/onboard?u=AA&p=BB",
        "BES995_1234",
        "",
    ],
)
def test_other_links_are_refused(url: str) -> None:
    with pytest.raises(ValueError, match="onboard"):
        parse_onboarding_link(url)


def test_name_that_does_not_carry_a_model_is_refused() -> None:
    with pytest.raises(ValueError, match="model"):
        parse_onboarding_link("https://coffee.sageappliances.com/onboard?n=Kitchen&u=AA&p=BB")


def test_pairing_code_is_kept_out_of_the_links_text() -> None:
    """The link ends up in tracebacks and logs; the code is as good as a password."""
    link = parse_onboarding_link(LINK)

    assert "0F1E2D3C" not in repr(link)
    assert "0F1E2D3C" not in str(link)


def test_advertisement_of_the_scanned_screen_is_recognised() -> None:
    """The machine broadcasts the session id of the QR code it is showing."""
    assert advertises_session({2389: bytes.fromhex("030300a1b2c3d4")}, "A1B2C3D4") is True
    assert advertises_session({2389: bytes.fromhex("03030011223344")}, "A1B2C3D4") is False
    assert advertises_session({}, "A1B2C3D4") is False


def api_recording(requests: list[httpx.Request]) -> BrevilleApiClient:
    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={})

    return BrevilleApiClient(
        get_id_token=AsyncMock(return_value="id-token"),
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )


@pytest.mark.asyncio
async def test_pair_sends_what_the_vendor_app_sends() -> None:
    requests: list[httpx.Request] = []
    api = api_recording(requests)

    await api.pair_appliance("auth0|123", "SERIAL1", "BES995", "0F1E2D3C", "Europe/London")

    (request,) = requests
    assert request.method == "POST"
    assert str(request.url) == "https://iot-api.breville.com/user/v1/user/auth0%7C123/appliances"
    assert json.loads(request.content) == {
        "serialNumber": "SERIAL1",
        "model": "BES995",
        "token": "0F1E2D3C",
        "timezone": "Europe/London",
        "locale": "en_us",
    }
    assert request.headers["sf-id-token"] == "id-token"


@pytest.mark.asyncio
async def test_pair_adds_the_wifi_address_only_when_given() -> None:
    requests: list[httpx.Request] = []
    api = api_recording(requests)

    await api.pair_appliance(
        "auth0|123", "SERIAL1", "BSV600", "CODE", "Europe/London", wifi_mac="AABBCCDDEEFF"
    )

    assert json.loads(requests[0].content)["wifiMacAddress"] == "AABBCCDDEEFF"


@pytest.mark.asyncio
async def test_unpair_deletes_the_appliance_from_the_account() -> None:
    requests: list[httpx.Request] = []
    api = api_recording(requests)

    await api.unpair_appliance("auth0|123", "SERIAL1")

    (request,) = requests
    assert request.method == "DELETE"
    assert (
        str(request.url)
        == "https://iot-api.breville.com/user/v1/user/auth0%7C123/appliances/SERIAL1"
    )


@pytest.mark.asyncio
async def test_client_pairs_for_the_logged_in_account_and_forgets_its_appliance_list() -> None:
    client = SageCoffeeClient(client_id="test", refresh_token="test")
    client._token_manager.auth0_sub = lambda: "auth0|123"  # type: ignore[method-assign]
    client._appliances = [Appliance(serialNumber="OLD", model="BES995")]
    api = AsyncMock()
    client._api_client = api

    await client.pair_appliance("SERIAL1", "BES995", "CODE", "Europe/London")

    api.pair_appliance.assert_awaited_once_with(
        "auth0|123", "SERIAL1", "BES995", "CODE", "Europe/London", None
    )
    # The list was read before pairing; the next use must fetch the new one.
    assert client._appliances is None
