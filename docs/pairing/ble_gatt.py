"""Connect to the machine over Bluetooth LE and list what it exposes. Reads only.

Usage: python docs/pairing/ble_gatt.py BES995_xxxx [--read]

The name is the n value of the QR link. Without --read only the layout is listed.
Every step has a time limit: the first attempt, without limits and on a weak
signal, hung with no prompt on either side.
"""

import asyncio
import sys

from bleak import BleakClient, BleakScanner

NAME = sys.argv[1]
READ = "--read" in sys.argv


def say(*parts: object) -> None:
    print(*parts, flush=True)


async def main() -> None:
    say("scanning")
    device = await BleakScanner.find_device_by_name(NAME, timeout=20.0)
    if device is None:
        say("not found: is the QR code screen showing?")
        return
    say("found, connecting")
    client = BleakClient(device, timeout=25.0)
    await asyncio.wait_for(client.connect(), 30)
    try:
        say("connected, mtu", client.mtu_size)
        for service in client.services:
            say("service", service.uuid)
            for char in service.characteristics:
                line = f"  char {char.uuid} props={','.join(char.properties)}"
                if READ and "read" in char.properties:
                    try:
                        value = await asyncio.wait_for(client.read_gatt_char(char), 8)
                        line += f" value={value.hex()} text={value.decode('utf-8', 'replace')!r}"
                    except Exception as err:  # report it and go on to the next one
                        line += f" read-error={type(err).__name__}: {err}"
                say(line)
    finally:
        await asyncio.wait_for(client.disconnect(), 10)


asyncio.run(asyncio.wait_for(main(), 80))
