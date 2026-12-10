"""Reading an appliance's identity over Bluetooth LE while it shows its pairing QR code.

Needs the optional ``bleak`` package: ``pip install "sagecoffee[ble]"``.
Nothing is written to the appliance.
"""

import asyncio
from dataclasses import dataclass

from sagecoffee.pairing import OnboardingLink, advertises_session

# Breville's appliance service. The vendor app reads these after connecting.
SERIAL_NUMBER_CHARACTERISTIC = "c6f2d9e3-49e7-4125-9014-bfc6d669ff01"
WIFI_MAC_CHARACTERISTIC = "c6f2d9e3-49e7-4125-9014-bfc6d669ff02"
WIFI_STATUS_CHARACTERISTIC = "c6f2d9e3-49e7-4125-9014-bfc6d669ff0c"

# The app's WifiConnectionStatus. Pairing needs the last one.
WIFI_STATUS_CLOUD_CONNECTED = 7
WIFI_STATUS_NAMES = {
    0: "unrecognised",
    1: "Wi-Fi not set up",
    2: "Wi-Fi network not found",
    3: "connecting to Wi-Fi",
    4: "wrong Wi-Fi password",
    5: "could not connect to Wi-Fi",
    6: "on Wi-Fi, not connected to the cloud",
    WIFI_STATUS_CLOUD_CONNECTED: "connected to the cloud",
}

# A read on a weak signal can hang without an error, so every step has a limit.
CONNECT_TIMEOUT = 30.0
READ_TIMEOUT = 10.0


class BluetoothError(Exception):
    """The appliance could not be found or read over Bluetooth."""


@dataclass(frozen=True)
class ApplianceIdentity:
    """What the appliance says about itself over Bluetooth."""

    serial_number: str
    wifi_mac: str
    wifi_status: int

    @property
    def is_cloud_connected(self) -> bool:
        return self.wifi_status == WIFI_STATUS_CLOUD_CONNECTED

    @property
    def wifi_status_name(self) -> str:
        return WIFI_STATUS_NAMES.get(self.wifi_status, f"status {self.wifi_status}")


async def read_identity(link: OnboardingLink, scan_timeout: float = 20.0) -> ApplianceIdentity:
    """
    Find the appliance showing this pairing link and read its serial number.

    Raises:
        BluetoothError: If bleak is missing, the appliance is not advertising
            this session, or it cannot be read
    """
    try:
        from bleak import BleakClient, BleakScanner
    except ImportError as err:
        raise BluetoothError(
            'Bluetooth support is not installed: pip install "sagecoffee[ble]"'
        ) from err

    seen_other_session = False

    def is_this_session(device: object, advertisement: object) -> bool:
        nonlocal seen_other_session
        name = getattr(advertisement, "local_name", None) or getattr(device, "name", None)
        if name != link.bluetooth_name:
            return False
        manufacturer_data = getattr(advertisement, "manufacturer_data", {})
        if advertises_session(manufacturer_data, link.unique_device_id):
            return True
        seen_other_session = True
        return False

    device = await BleakScanner.find_device_by_filter(is_this_session, timeout=scan_timeout)
    if device is None:
        if seen_other_session:
            raise BluetoothError(
                f"{link.bluetooth_name} is showing a newer QR code than this link. "
                "Scan the code that is on its screen now."
            )
        raise BluetoothError(
            f"{link.bluetooth_name} was not found over Bluetooth. It only advertises "
            "while its QR code screen is showing; keep that screen open and move closer."
        )

    client = BleakClient(device, timeout=CONNECT_TIMEOUT)
    try:
        await asyncio.wait_for(client.connect(), CONNECT_TIMEOUT)
        serial = await asyncio.wait_for(
            client.read_gatt_char(SERIAL_NUMBER_CHARACTERISTIC), READ_TIMEOUT
        )
        wifi_mac = await asyncio.wait_for(
            client.read_gatt_char(WIFI_MAC_CHARACTERISTIC), READ_TIMEOUT
        )
        wifi_status = await asyncio.wait_for(
            client.read_gatt_char(WIFI_STATUS_CHARACTERISTIC), READ_TIMEOUT
        )
    except TimeoutError as err:
        raise BluetoothError(
            f"{link.bluetooth_name} stopped answering over Bluetooth. "
            "The signal is probably too weak: move closer and try again."
        ) from err
    except Exception as err:
        raise BluetoothError(f"Could not read {link.bluetooth_name} over Bluetooth: {err}") from err
    finally:
        try:
            await asyncio.wait_for(client.disconnect(), READ_TIMEOUT)
        except Exception:
            pass

    if not serial or not wifi_status:
        raise BluetoothError(f"{link.bluetooth_name} returned no serial number or Wi-Fi status")
    return ApplianceIdentity(
        serial_number=bytes(serial).decode("ascii", "replace").strip("\x00 "),
        wifi_mac=bytes(wifi_mac).decode("ascii", "replace").strip("\x00 "),
        wifi_status=wifi_status[0],
    )
