# Sage Coffee Control Library

Python library and CLI for controlling Breville/Sage coffee machines via their cloud API.

> Maintained by [b0dea](https://github.com/b0dea), built on [simonjgreen/sagecoffee](https://github.com/simonjgreen/sagecoffee) and on work by other contributors: see [Credits](#credits).
> [CREDITS.md](CREDITS.md) lists what this project adds and where each part came from.

> **Security Warning**: This library handles authentication tokens that provide access to your coffee machine. Keep your tokens secure and never share them publicly. The refresh token in particular can be used to generate new access tokens indefinitely.

## Features

- OAuth authentication against Breville/Sage Auth0
- Automatic token refresh when tokens expire
- WebSocket connection for real-time state updates
- REST API for sending commands (wake, sleep, etc.)
- Appliance discovery (no need to hard-code serial numbers)
- CLI tool (`sagectl`) for command-line control
- Clean async Python API for integration into other projects

## Installation

```bash
# From source
git clone https://github.com/b0dea/sagecoffee.git
cd sagecoffee
pip install -e .

# With development dependencies
pip install -e ".[dev]"
```

## Quick Start

### 1. Bootstrap Authentication

First, you need to authenticate with your Breville account to obtain a refresh token:

```bash
# Bootstrap will prompt for your password (never stored)
sagectl bootstrap --username your.email@example.com

# Breville or Lelit machines: also set the brand's app identifier
sagectl bootstrap --username your.email@example.com --app brevilleCoffee
```

If your account has two-step verification enabled, you will be prompted for the code from your authenticator app (or pass it with `--otp`).

This stores your refresh token in `~/.config/sagecoffee/config.toml` with secure permissions (0600).

### 1b. Link Your Machine Without the App

The machine must be paired with your account before anything else works. If the Sage+ Coffee /
Breville+ Coffee app is not offered in your country, `sagectl` can do it. The
[step-by-step guide](docs/pairing.md#step-by-step) covers everything from creating the account
to checking the result, including the one step that is easy to miss: the machine's region has
to be a country where the app is offered. In short:

```bash
pip install "sagecoffee[ble] @ git+https://github.com/b0dea/sagecoffee"
sagectl pair
```

Connect the machine to Wi-Fi from its own screen first. Then open its QR code screen
(Settings > Connectivity > Connect to app), copy the link out of the code, and paste it when
`sagectl pair` asks. Stay close to the machine and keep the screen showing: the tool reads the
serial number over Bluetooth, and the code in the link stops working when the screen closes.
`sagectl unpair <serial>` removes the machine from the account.

This was done from a Mac. The Bluetooth part should work on Linux and Windows too, but nobody has
tried it there yet.

### 2. List Your Appliances

```bash
sagectl appliances
```

Output:
```
┏━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━┓
┃ Name                ┃ Model  ┃ Serial Number       ┃ Pairing Type ┃
┡━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━┩
│ Oracle Dual Boiler  │ BES995 │ nnnnnnnnnnnnnnnnn   │ wifi         │
└─────────────────────┴────────┴─────────────────────┴──────────────┘
```

### 3. Control Your Machine

```bash
# Wake up the machine
sagectl wake

# Put the machine to sleep
sagectl sleep

# Wake and wait until ready (with timeout)
sagectl wake --wait --timeout 300
```

### 4. Monitor State

```bash
# Stream state updates (press Ctrl+C to stop)
sagectl tail

# Get a single state snapshot
sagectl tail --once

# Output as JSON lines (for scripting)
sagectl tail --jsonl

# Show specific fields
sagectl tail --fields state,boiler
```

### 5. Check Up on a Machine

```bash
sagectl doctor
```

Checks each linked machine for the things that go wrong in practice: off the cloud, remote
power-on switched off by the machine's region, a clock in another time zone than this
computer's, faults, and a power-on request stuck in the cloud. It prints no serial numbers, so
the output can be pasted when asking for help, and exits with 1 if it found a problem.

### 6. More Settings

```bash
sagectl set auto-off --minutes 15          # 5, 10, 15 or 20
sagectl set temp-unit --unit fahrenheit    # the machine's screen only
sagectl set wake-schedule-remove --cron "30 6 * * 1-5"
sagectl set wake-schedule-remove --all
```

## Environment Variables

All configuration can be provided via environment variables:

| Variable | Description |
|----------|-------------|
| `SAGECOFFEE_CLIENT_ID` | OAuth client ID (has default, rarely needed) |
| `SAGECOFFEE_REFRESH_TOKEN` | Refresh token (or use config file) |
| `SAGECOFFEE_SERIAL` | Appliance serial number (optional, auto-discovered) |
| `SAGECOFFEE_MODEL` | Appliance model (default: `BES995`) |
| `SAGECOFFEE_APP` | App identifier: `sageCoffee` (default), `brevilleCoffee` or `lelitCoffee` |

## Configuration File

The config file is stored at `~/.config/sagecoffee/config.toml`:

```toml
refresh_token = "your_refresh_token"
serial = "nnnnnnnnnnnnnnn"
model = "BES995"
app = "sageCoffee"
```

**Important**: The config file contains sensitive tokens. It is created with restrictive permissions (0600). The CLI will warn you if permissions are too permissive.

## Python Library Usage

### Basic Usage

```python
import asyncio
from sagecoffee import SageCoffeeClient

async def main():
    async with SageCoffeeClient(
        client_id="your_client_id",
        refresh_token="your_refresh_token",
    ) as client:
        # List appliances
        appliances = await client.list_appliances()
        print(f"Found {len(appliances)} appliances")
        
        # Wake up the machine
        await client.wake()
        
        # Stream state updates
        async for state in client.tail_state():
            print(f"State: {state.reported_state}")
            if state.reported_state == "ready":
                break

asyncio.run(main())
```

### Using ConfigStore

```python
from sagecoffee import SageCoffeeClient
from sagecoffee.store import ConfigStore

async def main():
    store = ConfigStore()
    async with SageCoffeeClient.from_config(store) as client:
        await client.wake()
```

### Low-Level API Access

```python
from sagecoffee.auth import AuthClient
from sagecoffee.http_api import BrevilleApiClient
from sagecoffee.ws_client import BrevilleWsClient

# Direct auth client usage
auth = AuthClient(client_id="...")
tokens = await auth.password_realm_login(username, password)
tokens = await auth.refresh(tokens.refresh_token)

# Direct HTTP API usage
api = BrevilleApiClient(get_id_token=lambda: tokens.id_token)
await api.wake("SERIAL123")

# Direct WebSocket usage
ws = BrevilleWsClient(get_id_token=lambda: tokens.id_token)
await ws.connect()
await ws.add_appliance("SERIAL123")
async for state in ws.listen_states():
    print(state.reported_state)
```

## Token Refresh Logic

The library automatically handles token refresh:

1. **Expiry Detection**: Tokens are checked against their JWT `exp` claim, with a configurable skew (default 60 seconds before expiry).

2. **Automatic Refresh**: When a token is near expiry:
   - The `TokenManager` refreshes it using the stored refresh_token
   - An asyncio lock prevents concurrent refresh stampedes
   - The new refresh_token is persisted if it was rotated

3. **401 Handling**: If an API call returns 401:
   - The token is refreshed
   - The request is retried once

4. **WebSocket Reconnection**: If the WebSocket disconnects:
   - Exponential backoff with jitter
   - Token refresh before reconnect if near expiry
   - Automatic re-registration of appliances

## State Model

The `DeviceState` object provides convenient access to appliance state:

```python
state.reported_state      # "asleep", "warming", "ready", etc.
state.desired_state       # What state was requested
state.boiler_temps        # List of BoilerState objects (with role "brew"/"steam")
state.brew_boiler         # Brew BoilerState (index 1 on dual boiler, 0 on single boiler)
state.steam_boiler        # Steam BoilerState, or None on single boiler machines
state.is_single_boiler    # Whether the machine reports one boiler
state.grind_size          # Grinder setting
state.is_remote_wake_enabled  # Whether remote wake is allowed
state.timezone            # Configured timezone
state.wake_schedule       # [{"cron": "20 6 * * 1-5", "on": True}, ...]
state.errors              # Reported error names, e.g. ["WaterTankEmpty"]
state.signal_strength     # Reported Wi-Fi signal strength
state.firmware            # Reported firmware versions
state.raw_data            # Full raw state dict
```

## Wake Schedules

The appliance keeps a list of wake schedules (the app can create several). The
client reads the current list from the state stream and merges into it, so
schedules created elsewhere are kept:

```python
await client.set_wake_schedule("20 6 * * 1-5")             # add, or update the same cron
await client.set_wake_schedule("20 6 * * 1-5", enabled=False)
await client.disable_wake_schedule()                        # turn all off (kept in the list)
await client.disable_wake_schedule(cron="20 6 * * 1-5")     # turn one off
await client.remove_wake_schedule("20 6 * * 1-5")           # delete one
await client.remove_wake_schedule()                         # delete all
await client.get_wake_schedule()
```

Two schedules for the same time and days count as one, however the days are written
(`1-5` and `1,2,3,4,5`). An appliance holds at most ten. It ignores an empty list, so the
last schedule is deleted by sending `"none"`, which the client does for you.

## Two-Step Verification

```python
from sagecoffee import MfaRequiredError

try:
    await client.bootstrap(username, password)
except MfaRequiredError as err:
    await client.bootstrap_mfa(err.mfa_token, input("Code: "))
```

## Machine Configuration Defaults

Default settings discovered from a BES995 (Oracle Dual Boiler):

| Setting | Default | Notes |
|---------|---------|-------|
| Grind size | 19 | Range ~1-45 |
| Brew temp | 93.3°C | Boiler ID 1 |
| Steam temp | 131°C | Boiler ID 0 |
| Volume | 50 | 0-100 |
| Display brightness | 50 | 0-100 |
| Work light brightness | 100 | Cup warmer light, 0-100 |
| Auto-off time | 20 min | Idle time before sleep |
| Temp unit | 0 | 0=Celsius, 1=Fahrenheit |
| Theme | `"dark"` | Display theme |
| Timezone | `"Europe/London"` | Machine timezone |
| Wake schedule | `20 6 * * 1-5` | 6:20 AM weekdays (cron format) |

### State Report Structure

The WebSocket returns state reports with this structure:

```json
{
  "serialNumber": "nnnnnnnnnnnnnnnn",
  "messageType": "stateReport",
  "data": {
    "desired": { "REQUESTID": "None", "REQUEST": "None" },
    "reported": {
      "state": "ready",
      "cfg": {
        "default": {
          "work_light_brightness": 100,
          "brightness": 50,
          "theme": "dark",
          "vol": 50,
          "idle_time": 20,
          "wake_schedule": [{"cron": "20 6 * * 1-5", "on": true}],
          "temp_unit": 0,
          "timezone": "Europe/London"
        }
      },
      "grind": { "size_setting": 19 },
      "boiler": [
        { "id": 0, "temp_sp": 131, "cur_temp": 100 },
        { "id": 1, "temp_sp": 93.3, "cur_temp": 93.3 }
      ],
      "firmware": { "mcu0": "1.0.13", "appVersion": "1.1.20" }
    }
  }
}
```

## CLI Commands Reference

| Command | Description |
|---------|-------------|
| `sagectl bootstrap` | Authenticate and store refresh token |
| `sagectl refresh` | Manually refresh tokens |
| `sagectl appliances` | List discovered appliances |
| `sagectl tail` | Stream state updates |
| `sagectl wake` | Wake up appliance |
| `sagectl sleep` | Put appliance to sleep |
| `sagectl set wake-schedule` | Add/update (`--cron`), turn off (`--disable`) or list (`--show`) wake schedules |
| `sagectl config` | Show configuration |
| `sagectl raw ws '...'` | Send raw WebSocket message |
| `sagectl raw http METHOD /path '...'` | Send raw HTTP request |

### Common Options

- `--serial`, `-s`: Specify appliance serial number
- `--debug`: Enable debug logging (with redacted secrets)
- `--wait`, `-w`: Wait for state transition (wake/sleep)
- `--timeout`, `-t`: Timeout for wait operations
- `--jsonl`: Output as JSON lines
- `--once`: Exit after first state report

## Exit Codes

| Code | Meaning |
|------|---------|
| 0 | Success |
| 1 | Authentication failure |
| 2 | Configuration missing |
| 3 | Network failure |
| 4 | Timeout waiting for state |

## Development

```bash
# Install dev dependencies
pip install -e ".[dev]"

# Run tests
pytest

# Run tests with coverage
pytest --cov=sagecoffee

# Type checking
mypy src/sagecoffee

# Linting
ruff check src/sagecoffee

# Formatting
black src/sagecoffee tests
```

## Security Considerations

1. **Never commit tokens**: Add `config.toml` to your `.gitignore`
2. **Use environment variables in CI**: Don't store tokens in code
3. **Restrictive file permissions**: The library enforces 0600 on config files
4. **Token redaction**: Debug logs automatically redact sensitive values
5. **No password storage**: The bootstrap command never stores your password

## What the Cloud Offers, and Its Traps

[docs/api.md](docs/api.md) lists every call, state field, fault code and setting that is
known, each marked as tried on a real machine or taken from how the vendor app behaves, and the
gotchas that cost time to find: a refused power-on that fires later, the region that switches
remote power-on off, the time zone that cannot be set, and others.

## Known Endpoints

The library uses these Breville/Sage cloud endpoints:

- **OAuth**: `https://my.breville.com/oauth/token`
- **REST API**: `https://iot-api.breville.com/appliance/v1/...`
- **User API**: `https://iot-api.breville.com/user/v2/...`
- **WebSocket**: `wss://iot-api-ws.breville.com/applianceProxy`

## Contributing and Security

[CONTRIBUTING.md](CONTRIBUTING.md) says how to contribute and what must never go into the
repository; reports from other machine models are especially welcome.
[SECURITY.md](SECURITY.md) says how to report a vulnerability privately.

## Credits

- **[Simon Green](https://github.com/simonjgreen)** wrote the original library, [simonjgreen/sagecoffee](https://github.com/simonjgreen/sagecoffee): the login, the REST and WebSocket clients and `sagectl`. This project started from that work.
- **[claesmathias](https://github.com/claesmathias)**: two-step login, wake schedules, the Lelit brand and boiler roles for single- and dual-boiler machines.
- **[ITSpecialist111](https://github.com/ITSpecialist111)**, **[borsic77](https://github.com/borsic77)** and **[zales](https://github.com/zales)**: the water fault codes, the Oracle Jet findings and the out-of-order report handling, first written for the Home Assistant integration.
- **[b0dea](https://github.com/b0dea)** maintains this project: gathering the work above, the fixes from reviewing it, parsed faults, read-only models, and linking a machine without the vendor app (`sagectl pair`), with the protocol notes in [docs/pairing.md](docs/pairing.md).

The protocol notes also lean on public write-ups of the same Breville platform by [kedube](https://github.com/kedube/ha-breville-cooking), [bruhautomation](https://github.com/bruhautomation/BRUH-HA-Apps), [AndreKurait](https://github.com/AndreKurait/joule-kitchen) and [sjbertolani](https://github.com/sjbertolani/sousvide), for facts only: none of their code is used here. They are listed under Sources in [docs/pairing.md](docs/pairing.md).

## License

MIT License - see the LICENSE file. The copyright of the original work stays with Simon Green.

## Disclaimer

This is an unofficial library. It is not affiliated with, endorsed by, or supported by Breville or Sage. Use at your own risk.

It exists for interoperability: so that owners can use the connected features of machines they own with software of their choice. It contains no code, files or images from the vendor's apps or firmware, and it only talks to the vendor's service with the owner's own account. Using it may not be what the vendor's terms of service intend for that account; that choice is yours. Sage and Breville are trademarks of their owners and are named here only to say what the software works with.
