# The Sage/Breville coffee cloud, as far as it is known

What a connected coffee machine can be asked and what it tells, gathered from two places:

- **seen**: tried against a real Oracle Dual Boiler (BES995, firmware `sompro_image` 2.13.11)
  through this library.
- **app**: what the vendor's app (Sage+ Coffee 1.33.0) sends, expects and offers. Not every
  such item was tried, and the app covers models nobody here owns.

Each fact below says which. A few come from other owners' pull requests on the original project and say
so. Linking a machine to an account has its own page:
[pairing.md](pairing.md).

## The short version

- There is no local API. The machine has no open ports; everything goes through the cloud.
- The machine tells little: state, two boiler temperatures, grind size, a handful of
  settings, faults, firmware versions. No shot counter, no water level, no milk, no hopper,
  no drink profiles, no descale countdown on a BES995 (app: it shows none of these for
  coffee machines).
- It can be told: on, off, five display and sound settings, auto-off time, temperature unit,
  and up to ten wake schedules.
- Commands have no reply. A request answers `{"msg": "successful update"}` whether or not the
  machine will act on it; the only proof is the next state report.

## Servers and login

| What | Address |
|---|---|
| Login | `POST https://my.breville.com/oauth/token` |
| REST | `https://iot-api.breville.com`, under `/user/…`, `/appliance/v1/…`, `/notification/v1/…` |
| State stream | `wss://iot-api-ws.breville.com/applianceProxy` |

Every REST request carries `sf-id-token: <id token>` and `app: sageCoffee` (or
`brevilleCoffee`, `lelitCoffee`). The `app` value must match the brand the account was made
with, or the appliance list comes back empty.

## REST calls

`{sub}` is the account id from the login token, `{serial}` the machine's serial number.

| Call | Body | Known from |
|---|---|---|
| `GET /user/v2/user/{sub}/appliances` | | seen: `{appliances: [{model, serialNumber, name, pairingType, itemNumber, purchaseDate, storeName}], ownedModels}` |
| `POST /user/v1/user/{sub}/appliances` | `{serialNumber, model, token, timezone, locale}` | seen: links a machine, see pairing.md |
| `DELETE /user/v1/user/{sub}/appliances/{serial}` | | app: unlinks |
| `POST /appliance/v1/appliances/{serial}/set-coffeeParams` | `{"state": "ready"}` or `{"state": "asleep"}` | seen: on and off |
| same | `{"cfg": {…}}` | seen: settings, see below |
| `POST /appliance/v1/appliances/{serial}/name` | `{applianceName}` | app; used by this library's rename |
| `GET /appliance/v1/appliances/{serial}/model` | | seen: `{model, itemNumber}` |
| `POST /appliance/v1/appliances/{serial}/purchaseDate` | `{purchaseDate, storeName}` | app: the warranty registration card |
| `GET /user/v3/user/{sub}/cook-history?locale=en_us` | | seen: `{cookHistory: []}` for a coffee machine |
| `GET /user/v2/user/{sub}/app-settings` | | seen: the app's feature flags, nothing about the machine |
| `POST /appliance/v1/appliances/{serial}/ota-consent` | not known | app: defined, never called |
| `POST /appliance/v1/appliances/{serial}/adjust-volume/{vol}` | `{applianceModel, firmware, timestamp}` | app: defined, never called |
| `POST /appliance/v1/appliances/{serial}/send-coffeeSync` | brew profiles | app: BES1010 only |

The notification API (`/notification/v1/registerDevice` and friends) registers a phone's push
token with the vendor. It delivers nothing a state report does not; see
[Events](#events).

## The state stream

Send `{"action": "addAppliance", "serialNumber", "app", "model"}` after connecting, and
`{"action": "ping"}` now and then. Messages arrive as
`{serialNumber, messageType, data, version}`.

| `messageType` | Meaning |
|---|---|
| `stateReport` | The whole state: `data = {reported, desired, delta?}`. Seen. |
| `changeReport` | Part of it, to merge in; one whose `version` is not newer is dropped. App; not yet seen from a BES995. |
| `syncCookHistoryReport` | Seen once after connecting, with an empty `document`. Meant for cooking appliances. |
| `pong` | Reply to a ping. |

The app also knows of `applianceDataPoint`, `buttonPressResult`, `timelineReport`,
`syncCarouselReport`, `syncFavoritesReport` and `cookHistoryModifiedNotification`. It uses none of them for
coffee machines.

### What a BES995 reports (seen)

```json
{
  "state": "ready",
  "model": "BES995",
  "firmware": {"mcu0": "…", "sompro_image": "…", "appVersion": "…", "otaServiceVersion": "…"},
  "pairing": {"last_paired": 0, "remote_wake": true},
  "cfg": {"default": {
    "work_light_brightness": 100, "brightness": 50, "theme": "dark", "vol": 50,
    "idle_time": 20, "wake_schedule": "none", "temp_unit": 0, "timezone": "Europe/London"
  }},
  "grind": {"size_setting": 23},
  "errors": [],
  "boiler": [{"id": 0, "temp_sp": 131, "cur_temp": 131}, {"id": 1, "temp_sp": 93.3, "cur_temp": 93.3}]
}
```

- Boiler 0 is steam, boiler 1 is brew. Temperatures are Celsius whatever `temp_unit` says.
- The machine counts as ready when the brew boiler reaches its target; the steam boiler may
  still be heating (from another owner's recorded warm-up).
- `name` and `serialNumber` in the report both hold the serial number.
- `desired` normally holds only `REQUESTID`, `REQUEST` and `PACKAGE_VERSION`. The machine
  empties the rest of it each time it acts on a change.
- While warming up it reports about every 15 seconds (another owner's figure); otherwise
  when something changes.
- Seen reported at once: a change of grind size or of the brew temperature target made on
  the machine. Raising the target sends the machine to `warming` and back to `ready`.
- Seen: asleep, it reports an empty `boiler` list, and the first `warming` report after
  switch-on can still have none.
- Not reported in any way: starting the grinder, a shot, steam or hot water (each was started
  briefly; a completed shot was not tried). The account's cook history stayed empty.

### State values

Seen on a BES995: `asleep`, `warming`, `ready`, `offline`. The app's list for all coffee
models adds `active` and `busy` (shown as "In use"), `idle`, `onboarding`,
`physicalButtonPress` and `virtualButtonPress`.

`desired.REQUEST` is the firmware update request (app): `None`, `USERCONSENT`, `OTA`
("Updating firmware" in the app), `CANCELLED`, `FAILED`. Only `None` has been seen.

### Faults

`errors` is a list of `{code}` on a BES995 (seen); the app also reads a `ts` beside it. `sagecoffee.errors.ERROR_NAMES` names the 28 codes the
vendor app knows. Seen: 29120 `WaterTankEmpty` within seconds of pulling the tank out of a
BES995, cleared when it went back, with a bounce while it was being seated. The app treats 29120 and 31102 `LowWaterLevel` as "fill or insert the water tank" and has no
text for any other code.

## Settings

All go as `{"cfg": {key: value}}` to `set-coffeeParams`. The cloud files the key under
`desired.cfg.default` and the machine either applies it and reports it, or does not.

| Key | Values | Status |
|---|---|---|
| `brightness` | 0–100, the app steps by 10 | seen |
| `work_light_brightness` | 0–100, step 10 | app |
| `vol` | 0–100, step 10 | app |
| `theme` | `light`, `dark` | app |
| `temp_unit` | 0 Celsius, 1 Fahrenheit (the machine's screen only) | seen; the app never writes it |
| `idle_time` | 5, 10, 15 or 20 minutes | seen; the app never writes it |
| `wake_schedule` | list of `{cron, on}`, or `"none"` | seen |
| `timezone` | | seen: **ignored**, see pairing.md |

### Wake schedules

- An entry is `{"cron": "30 6 * * 1-5", "on": true}`: minute, hour, two stars, days. Days are
  1 (Monday) to 7 (Sunday), as ranges or lists; `*` is every day.
- The whole list is sent every time. Adding, switching one off and deleting one are all
  rewrites of the list. Seen.
- **An empty list is ignored.** Deleting the last schedule means sending the string `"none"`,
  which is also what the machine reports when it has none. Seen.
- The app allows ten schedules and refuses two for the same time and day.
- Times are in the machine's own time zone, `cfg.default.timezone`.

## Gotchas

Each of these cost time to find.

1. **A refused power-on is not dropped.** If the machine ignores `state: ready` (see 2), the
   request stays in `desired` and the machine switches on by itself when it next accepts
   remote power-on. Sending `state: asleep` clears it. This library refuses to send a
   power-on to a machine that reports `pairing.remote_wake: false`.
2. **The region set on the machine decides remote power-on.** In a region where the vendor
   app is not offered the machine stays linked, reports, and can be switched off, but ignores
   power-on and hides its pairing screen. Details in pairing.md.
3. **The machine's time zone follows its region** and cannot be set through the cloud. Wake
   schedules run on that clock.
4. **An auto-off time the machine does not offer resets it.** A BES995 sent 30 or 60 for
   `idle_time` did not just refuse: it went back to 20. Send only 5, 10, 15 or 20.
5. **"successful update" means nothing.** It is the cloud accepting the request, not the
   machine. Wait for the next report.
   A command produces two reports. The first comes at once and still shows the machine's old
   value, with the new one waiting in `desired.cfg.default`; the second shows it applied and
   `desired` emptied. A display that reads only `reported` flips back to the old value in
   between.
6. **Settings need the machine awake** according to the app, which greys them out for a
   sleeping machine. Not checked here.
7. **The Oracle Jet (BES985) ignores commands.** Its Wi-Fi is for firmware updates; the cloud
   accepts a command and the pending value then sticks in `desired`.
8. **The `app` header must match the account's brand**, or the account looks empty.
9. **Reports can arrive out of order** after a reconnect (another owner's finding); compare
   `version`.

## Events

The vendor's push notifications for coffee machines are four (app): warming up started,
ready, switched off, and water low. All four can be read off the state stream instead:

| Vendor event | From the reports |
|---|---|
| `powerOnStarted` | `state` becomes `warming` |
| `applianceReady` | `state` becomes `ready` after `asleep` or `warming` |
| `powerOff` | `state` becomes `asleep` |
| `applianceLowWater` | `errors` gains 29120 or 31102 |

Take care with `ready`: a machine that drops off the cloud and returns goes `offline` then
`ready` again without having warmed up.

## Models

From what the vendor app offers for each model; `sagecoffee.profiles` holds the same table.
Only the BES995 was tried.

| | BES995 | BAE850 | BES1010 | BES985 |
|---|---|---|---|---|
| Remote power and heating progress | yes | yes | no | no |
| Shown as a live state in the app | yes | yes | yes | no |
| Maintenance countdowns (descale, filter, group head) | no | no | yes | no |
| Brew profiles sent to the machine | no | no | yes | no |

## Not done on purpose

- Only the calls an owner's own account is meant to make are described and used here.
- Nothing here bypasses the region setting. It is decided by the machine.
- Brew temperature, steam temperature and grind size are reported but no way to set them is
  known. The app has none, and guessing at a heater's setpoint is not worth the risk.
