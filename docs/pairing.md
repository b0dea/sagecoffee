# Linking a machine to your account without the vendor app

Sage/Breville Wi-Fi coffee machines only appear in the cloud API, and so in Home Assistant, once
they are linked ("paired") to an account. The vendor app does that, and the app is not offered
in every country's app store. This is how linking works and how `sagectl pair` does it.

First done on a Sage Oracle Dual Boiler (BES995) on 2026-12-10, with an account created on
`sageappliances.com` that had never been used in the app.

**Tested from a Mac only.** The Bluetooth part uses [bleak](https://github.com/hbldh/bleak),
which also runs on Linux and Windows, but nobody has tried it there yet. A report is welcome.

This exists for interoperability: so that someone who owns one of these machines can use its
connected features where the vendor's app is not available to them. It links your own machine
to your own account, with the code the machine itself shows you.

## How linking works

Worked out from how the vendor app (Sage+ Coffee 1.33.0) links a machine, then done for real.

1. The machine shows a QR code: Settings → Connectivity → Connect to app, or the screen that
   offers the app download. It is a link,
   `https://coffee.sageappliances.com/onboard?n=<name>&u=<8 hex>&p=<8 hex>`.
   - `n` is the machine's Bluetooth name: the model, `_`, four digits.
   - `u` is the id of this pairing session.
   - `p` is the session's code.
   - `u` and `p` are new every time the screen is opened.
2. While the screen shows, the machine advertises over Bluetooth LE under the name `n`, and the
   advertisement's manufacturer data ends with `u`. It stops when the screen closes.
3. The app connects (no passkey) and reads from service
   `c6f2d9e3-49e7-4125-9014-bfc6d669ff00`: the serial number (`ff01`), the Wi-Fi MAC (`ff02`)
   and the Wi-Fi connection status (`ff0c`). Status values: 1 not set up, 2 network not found,
   3 connecting, 4 wrong password, 5 failed, 6 on Wi-Fi, 7 connected to the cloud. `ff07` is an
   "endpoint index" naming the cloud environment the machine uses.
4. If the status is 7 the app goes straight to linking. If not, it sets up Wi-Fi over Bluetooth
   first (Amazon FreeRTOS Wi-Fi provisioning); we did not need or build that, because the
   machine joins Wi-Fi from its own screen.
5. Linking is one request with the account's token:

   ```
   POST https://iot-api.breville.com/user/v1/user/{sub}/appliances
   {"serialNumber": "<serial>", "model": "BES995", "token": "<p>",
    "timezone": "Europe/London", "locale": "en_us"}
   ```

   For three cooking models (BOV950, BSV600, BES87x) the app adds `wifiMacAddress`. Nothing is
   written to the machine.
6. Removing: `DELETE https://iot-api.breville.com/user/v1/user/{sub}/appliances/{serial}`.

In this library: `sagecoffee/pairing.py` (the link), `sagecoffee/ble.py` (the Bluetooth read),
`pair_appliance` and `unpair_appliance` on the clients, and the commands `sagectl pair` and
`sagectl unpair`.

### Linking a machine

```bash
pip install "sagecoffee[ble] @ git+https://github.com/b0dea/sagecoffee"
sagectl bootstrap --username <email> --app sageCoffee     # once; asks for the password
sagectl pair                                               # asks for the link from the QR code
```

- Open the QR screen and keep it showing. Copy the link out of the code (on an iPhone: photo,
  then press and hold the code in Photos, Copy Link).
- Run `sagectl pair` close to the machine and paste the link when asked. It is not echoed.
- Do not put the link on the command line: a shell escapes its `?` and `&`, and a shell
  command guard may refuse the paste.
- A stale link gives "showing a newer QR code"; an unreachable machine gives "not found over
  Bluetooth". `--serial` skips Bluetooth if the serial is already known.

## What a freshly linked BES995 reports

The first state report after linking (firmware `sompro_image` 2.13.11):

- Boilers: index 0 is steam (setpoint 131), index 1 is brew (93.3).
- `cfg.default` is nested and holds `work_light_brightness`, `brightness`, `theme`, `vol`,
  `idle_time`, `temp_unit`, `timezone`. The time zone is the one the pairing request sent.
- `wake_schedule` is the **string** `"none"` when no schedule exists, not a list.
- `pairing.remote_wake` is `true`, `errors` is `[]`, and the shadow `version` is 1: linking
  creates a new shadow.
- `reported.name` and `reported.serialNumber` both hold the serial number.

## The region set on the machine

Seen on a BES995 (firmware `sompro_image` 2.13.11) by switching the region on the machine
between one where the vendor app is offered and one where it is not, with the link in place:

| | App offered | App not offered |
|---|---|---|
| Stays linked and reports its state | yes | yes |
| `pairing.remote_wake` in the report | `true` | `false` |
| Accepts `state: asleep` from the cloud | yes | yes |
| Accepts `state: ready` from the cloud | yes | no |
| Shows the "Connect to app" QR screen | yes | no |

- The machine decides this itself. The cloud holds no region, and the vendor app makes no
  region check of its own.
- A refused `state: ready` is not dropped. It stays in the shadow's `desired` and the machine
  acts on it when remote power-on comes back, so it can switch on some time later.
- Changing the region does not unlink the machine, and switching back restores remote
  power-on without linking again.
- In a region with the app, the machine keeps its own clock from the network and
  `cfg.default.timezone`, and its date and time menu is locked. Choosing a region sets that
  time zone to the region's own.
- The time zone cannot be changed through `set-coffeeParams`. The cloud answers "successful
  update" and puts `cfg.default.timezone` in `desired`, but the machine never applies it and
  clears it with the next change it does apply. Other settings sent the same way work:
  `{"cfg": {"brightness": 40}}` was applied within seconds. The pairing request is the one
  place a time zone was seen to reach the machine.

## Still not known

- What the server answers for a wrong or expired code, or for a machine already linked to
  another account. Only the successful case was seen.
- What `ff07` values mean beyond "an index of the cloud environment". The machine read 3.
- Whether linking again from another account removes the first link.
- Whether linking again from the same account is accepted, and whether it sets the time zone
  again.
- Which regions the machine counts as having the app. Two with the app and one without were
  tried.
- Whether models other than the BES995 behave the same. The vendor app links the BES985,
  BES1010 and BAE850 the same way.

If you link another model, or see a refusal, please open an issue with what `sagectl pair`
printed. Leave out the link, the code in it and your serial number.

## Keep these to yourself

The code in the QR link works like a password while that screen is showing: with it and the
serial number, the machine can be linked to any account. Do not post the link, a photo of the
QR code or the serial number. `sagectl pair` asks for the link without echoing it and does not
log it.

## Sources

| What | Where |
|---|---|
| The linking call, the link's fields, the status values | How the vendor app, Sage+ Coffee 1.33.0, links a machine |
| The same cloud for cooking appliances | `kedube/ha-breville-cooking` `docs/api.md`; `bruhautomation/BRUH-HA-Apps` `bruh-cooking/docs/api.md` |
| The same Bluetooth platform (Joule Turbo) | `AndreKurait/joule-kitchen` `docs/PROTOCOL.md`, `src/device/protocol.ts`; `sjbertolani/sousvide` `research/FINDINGS.md` |
| Amazon FreeRTOS BLE services | `amazon-freertos-ble-android-sdk` (`AmazonFreeRTOSConstants.java`) |
| Manual | `https://assets.breville.com/BES995/BES995_ANZ_IB_A25_LR.pdf`, pages 9 and 12 |
| App store availability | `https://itunes.apple.com/lookup?id=6744199286&country=<cc>` |
