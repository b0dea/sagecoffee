"""List nearby Bluetooth LE advertisers that look like a Sage/Breville machine.

The machine only advertises while its "Connect to app" QR code screen is showing.
Run with bleak installed: python docs/pairing/ble_scan.py
"""

import asyncio
import re

from bleak import BleakScanner

WANTED = re.compile(r"BES|SES|sage|breville|oracle", re.IGNORECASE)


async def main() -> None:
    found = await BleakScanner.discover(timeout=12.0, return_adv=True)
    print(f"{len(found)} advertisers seen")
    for device, adv in found.values():
        name = adv.local_name or device.name or ""
        if WANTED.search(name):
            manufacturer = {key: value.hex() for key, value in adv.manufacturer_data.items()}
            print(
                f"name={name} rssi={adv.rssi} services={adv.service_uuids} "
                f"manufacturer={manufacturer}"
            )


asyncio.run(main())
