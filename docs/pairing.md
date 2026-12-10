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

## Which case are you in?

| Your situation | What to do |
|---|---|
| The Sage+ Coffee or Breville+ Coffee app is in your app store | Link the machine with the app, as its manual says. Nothing here is needed; go straight to the Home Assistant integration or `sagectl`. |
| The app is not in your app store | Follow [Step by step](#step-by-step) below. |
| The machine is linked, but switching it on remotely does nothing | The region on the machine is one without the app. See [step 2](#2-set-the-machines-region) and [If something goes wrong](#if-something-goes-wrong). |
| The machine is linked, but its clock is wrong and cannot be set | The clock follows the region. See [step 2](#2-set-the-machines-region). |
| "Connect to app" is missing from the machine's menu | Same cause: the region. See [step 2](#2-set-the-machines-region). |

## Step by step

For a machine that has never been linked, in a country where the app is not offered.

**You need:** the machine, a computer with Bluetooth that can sit within a couple of metres of
it (a Mac is what this was tested with), Python 3.11 or newer on that computer, and a phone
with a camera.

### 1. Create an account

On the brand's own website (`sageappliances.com` or `breville.com`), create an account with an
**e-mail address and a password**. Not "Sign in with Google" or Apple: the tool signs in with a
password.

### 2. Set the machine's region

In the machine's settings, set its country or region to **one where the vendor app is
offered**. This is the step that is easy to miss, and it matters three times over:

- Only then does the machine show the "Connect to app" screen that linking needs.
- Only then does it obey a remote power-on afterwards.
- The machine takes its **time zone** from the region and its clock cannot be set by hand in
  such a region. So choose a country **that shares your clock**, summer time included.

Countries whose App Store carried Sage+ Coffee in December 2026: Austria, Belgium, Denmark,
Finland, France, Germany, Ireland, Italy, the Netherlands, Norway, Poland, Portugal, Spain,
Sweden, Switzerland and the United Kingdom. The machine's own idea of this list was not read
out; the test is whether "Connect to app" appears in its menu.

Leave the region there afterwards. Changing it later resets the time zone, and changing it to
a country without the app switches remote power-on off again (the machine stays linked).

### 3. Put the machine on Wi-Fi

From the machine's own screen, as its manual describes. Wait until it shows as connected.

### 4. Install the tool and sign in

On the computer:

```bash
python3 -m venv sage && source sage/bin/activate
pip install "sagecoffee[ble] @ git+https://github.com/b0dea/sagecoffee"
sagectl bootstrap --username you@example.com --app sageCoffee
```

It asks for the account's password and does not store it. For a Breville account use
`--app brevilleCoffee`.

### 5. Show the QR code and copy its link

On the machine: **Settings → Connectivity → Connect to app**. A QR code appears. Keep that
screen showing until the end: the machine only answers over Bluetooth while it shows, and the
code in the link is new each time the screen is opened.

The QR code holds a link. Get it as text, without opening it:

- iPhone: take a photo, open it in Photos, press and hold the code, **Copy Link**.
- Android: point Google Lens or the camera at it and choose to copy the address (not tried
  here).

Then get that text to the computer (a note, a message to yourself). It starts with
`https://coffee.sageappliances.com/onboard?`.

### 6. Link

With the computer close to the machine:

```bash
sagectl pair
```

Paste the link when asked; it is not shown as you paste. Do not put the link on the command
line itself: a shell changes its `?` and `&`. The tool finds the machine over Bluetooth, reads
its serial number, and links it to your account. It prints `Linked.` and lists the machine.

### 7. Check

```bash
sagectl doctor
```

It should report the machine connected, remote power-on allowed, and its clock matching the
computer's. If one of those is a problem, it says why.

### 8. Use it

- Home Assistant: install [b0dea/sageha](https://github.com/b0dea/sageha) and sign in with the
  same account.
- Or the command line: `sagectl wake`, `sagectl sleep`, `sagectl tail`.

## If something goes wrong

| What you see | Why | What to do |
|---|---|---|
| No "Connect to app" in the machine's menu | The region is a country without the app | Step 2 |
| `sagectl pair`: "showing a newer QR code" | The link is from an earlier opening of the screen | Copy the link again from the code showing now |
| `sagectl pair`: "not found over Bluetooth" | The QR screen closed, or the computer is too far away | Reopen the screen, move closer, run it again |
| `sagectl pair`: "not connected to the cloud yet" | The machine is not on Wi-Fi, or has only just joined | Step 3, wait a minute, run it again |
| `sagectl appliances` shows nothing after linking | The account's brand and `--app` differ | Sign in again with the other `--app` |
| Power-on does nothing; `sagectl doctor` says remote power-on is off | The region was changed to a country without the app | Step 2. No need to link again |
| The machine's clock is an hour or more off and its date and time menu is locked | The region's time zone is not yours | Choose a region that shares your clock |
| The machine switches on by itself some time after a power-on that did nothing | The refused request was still waiting in the cloud | Send a power-off once to clear it |

To undo everything: `sagectl unpair <serial>` removes the machine from the account.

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
| The same cloud for cooking appliances | [kedube/ha-breville-cooking](https://github.com/kedube/ha-breville-cooking) `docs/api.md`; [bruhautomation/BRUH-HA-Apps](https://github.com/bruhautomation/BRUH-HA-Apps) `bruh-cooking/docs/api.md` |
| The same Bluetooth platform (Joule Turbo) | [AndreKurait/joule-kitchen](https://github.com/AndreKurait/joule-kitchen) `docs/PROTOCOL.md`, `src/device/protocol.ts`; [sjbertolani/sousvide](https://github.com/sjbertolani/sousvide) `research/FINDINGS.md` |
| Amazon FreeRTOS BLE services | [aws/amazon-freertos-ble-android-sdk](https://github.com/aws/amazon-freertos-ble-android-sdk) (`AmazonFreeRTOSConstants.java`) |
| Manual | `https://assets.breville.com/BES995/BES995_ANZ_IB_A25_LR.pdf`, pages 9 and 12 |
| App store availability | `https://itunes.apple.com/lookup?id=6744199286&country=<cc>` |
