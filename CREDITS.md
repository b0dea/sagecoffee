# Credits and origins

`b0dea/sagecoffee` began as a copy of
[simonjgreen/sagecoffee](https://github.com/simonjgreen/sagecoffee), Simon Green's library and
command-line tool for the Sage/Breville coffee machine cloud, and is built on it. It carries
work by several people that was tested but never merged there, adds its own, and is the library
the [b0dea/sageha](https://github.com/b0dea/sageha) Home Assistant integration installs. The
people are named in the [README](README.md#credits); this page says which part came from where.

## What this project adds to the original

| Change | Where it came from |
|---|---|
| Two-step login (MFA), wake schedules that keep the ones made in the app, the Lelit brand, boiler roles for single- and dual-boiler machines | [simonjgreen/sagecoffee#27](https://github.com/simonjgreen/sagecoffee/pull/27) by claesmathias |
| Faults read as codes with names (`DeviceState.errors`, `sagecoffee.errors`). A BES995 sends `{"code": 29120}`, which used to become a string | this project; payload from [simonjgreen/sageha#62](https://github.com/simonjgreen/sageha/pull/62) |
| A state report that arrives late no longer rolls the state back | this project; first fixed in the integration by zales |
| `changeReport` messages are merged into the last full state | this project; [simonjgreen/sagecoffee#28](https://github.com/simonjgreen/sagecoffee/issues/28) |
| Commands to a model that never applies them (Oracle Jet) raise `UnsupportedCommandError` | this project; [simonjgreen/sagecoffee#28](https://github.com/simonjgreen/sagecoffee/issues/28) |
| `SageCoffeeClient(on_raw_message=...)` hands every WebSocket message to the caller | this project |
| `sagectl pair` and `sagectl unpair`: link an appliance to the account without the vendor app, which is not offered in every country. `sagecoffee.pairing`, `sagecoffee.ble` (optional extra `ble`) | this project; done on a BES995 |
| Deleting wake schedules: one (`remove_wake_schedule`) or all. The appliance ignores an empty list; the last schedule goes by sending `"none"` | this project; done on a BES995 |
| Schedules for the same time and days count as one however the days are written (`1-5`, `1,2,3,4,5`), so changing one made in the app no longer adds a second | this project |
| Auto-off time (5, 10, 15 or 20 minutes) and the screen's temperature unit: `set_auto_off_minutes`, `set_temperature_unit`, `sagectl set auto-off`, `sagectl set temp-unit` | this project; found by trying them on a BES995, the app writes neither |
| A power-on to a machine that reports remote power-on off raises `RemoteWakeDisabledError` instead of being queued in the cloud | this project; seen on a BES995 |
| `sagectl doctor`: checks connection, remote power-on, the machine's clock and faults (`sagecoffee.checkup`) | this project |
| Names for all 28 fault codes the vendor app knows | this project |
| One table of what is known about each model, and whether it was tested, reported by an owner or only read from the vendor app (`sagecoffee.profiles`); `sagectl doctor` and the read-only check use it | this project |

The table is kept up to date as things are added.

## Documentation

- [docs/pairing.md](docs/pairing.md): how linking a machine without the vendor app works,
  what the region set on the machine switches, and what is still not known.
- [docs/api.md](docs/api.md): every call, state field, fault code and setting that is known,
  and the traps.

Reports from other models are welcome.

## Installing

Releases are git tags. Nothing from this project is published to PyPI.

```bash
pip install "sagecoffee @ git+https://github.com/b0dea/sagecoffee@<tag>"
```

## Relation to the original

This is its own project. It does not open pull requests on the original, and its git history
starts with this project: the original's history is at the address above. Its changes are
MIT-licensed like the original, and anyone, the original's author included, is welcome to take
them. Fixes made in the original later are brought in by hand, with credit here.
