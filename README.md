# Ultimate 2C on iPhone & Mac

Make an **8BitDo Ultimate 2C Wireless (WUKONG, firmware 1.09)** appear as a native controller on **iPhone** and
**Mac** over Bluetooth — no jailbreak, no app, no dongle.

This repository is the hardware-verified record of the work. It documents two firmware approaches:

- **Recommended (currently installed):** the [U2C Firmware Toolkit](https://github.com/arithon-f/8bitdo-ultimate-2c-toolkit)
  recipe that presents the controller as an **Xbox Series X|S** controller, with Bluetooth rumble, 7.5 ms input in
  macOS Game Mode, on-controller settings, four pairing channels, processor rest and battery logging.
- **Minimal (original):** a 6-byte GATT PnP ID change (`0x301b` → `0x6002`, SN30 Pro+) in
  [`tools/identity_patch.py`](tools/identity_patch.py). No rumble. Verified on an iPhone 13 mini; details in
  [`documentation/GUIDE.md`](documentation/GUIDE.md) and [`documentation/TEST-REPORT.md`](documentation/TEST-REPORT.md).

> The documentation in `documentation/` records the original minimal patch. The current firmware is the toolkit
> recipe described below; `tools/identity_patch.py` is kept for the minimal path and rollback research.

## What the installed recipe does

| Feature | Status |
| --- | --- |
| Native Xbox Series X\|S identity over Bluetooth (`045e:0b13`, name "8BitDo Ultimate 2C (X/S)") | Verified on Mac (HID descriptor hash matches Xbox descriptor; GameController reports Xbox One, SDL3 reports Xbox Series X) |
| Rumble over Bluetooth | Verified on Mac over BLE (direct HID reports + `SDL_RumbleGamepad`; motor physically audible; still to confirm in iPhone games) |
| Game Mode input cadence on Mac | Verified: **7.5 ms / 133 Hz** with Game Mode on, versus 15 ms / 107 Hz off |
| Finer stick movement (`stick_precision`, threshold 20 → 14 of 4096) | Installed; full 0–65535 stick range seen in capture; slow-aim stepping not measured |
| Controller settings (dead zones, stick/trigger ranges, L4/R4 mapping, vibration strength, idle timeout, button layout) | Verified over cable: setting vibration to 0 silenced rumble, reloading defaults restored it |
| Several Bluetooth devices (4 pairing channels) | Record present and valid; controller is on channel 3. Physical power-on switching not yet tested |
| Fixes + Processor rest + battery log | Installed; battery log parsed (3 power-ons, 14 min, 14.98 ms logged interval) |
| Battery level (measured table) | Installed; firmware read 100%, 4236 mV by cable. Full-discharge accuracy not tested |
| Battery alerts | Installed: ring blink and motor pulses for low battery and charging start/complete. Not yet observed physically (needs low charge or a charge transition) |
| iPhone / iOS | Original 6-byte patch verified on iPhone 13 mini (iOS 27.2.1). The current Xbox identity recipe is Mac-verified; iPhone re-pairing and in-game rumble are not yet re-tested |

Not installed: `ble_fast` (7.5 ms request is ignored by Apple and drains more battery), `cable_360` (keeps the
Settings tab working over cable), `bt_rumble_long`, ring dimming.

## Installation (recommended: U2C Firmware Toolkit recipe)

### Requirements

- **8BitDo Ultimate 2C Wireless** on stock firmware **1.09**, with a USB cable.
- A Mac running macOS 13 or later (to run the toolkit). iPhone pairing happens after flashing.
- Python 3.12+ if using the command line, or the toolkit app / Homebrew package.

### 1. Get the toolkit

Use the [upstream releases](https://github.com/arithon-f/8bitdo-ultimate-2c-toolkit/releases) app, or install via
Homebrew, or clone the source used for this controller:

```bash
mkdir -p repositories
git clone https://github.com/arithon-f/8bitdo-ultimate-2c-toolkit.git repositories/8bitdo-ultimate-2c-toolkit
cd repositories/8bitdo-ultimate-2c-toolkit
git checkout v1.3.0   # v1.3.0 + two docs-only commits (HEAD 4e89649) was the exact tree used
```

`repositories/` is gitignored here: the toolkit is GPL-3.0-or-later and is not vendored in this repository. Keep
`firmware/original/u2c_1.09_1948.dat` untouched or let the toolkit download stock 1.09 itself.

### 2. Back up the controller (cable)

Turn the controller on and connect it by USB cable. The backup contains your pairing keys and calibration — never
commit or share it.

```bash
python3 -m u2c_customfw backup
```

The backup is saved under `~/Library/Application Support/u2c-customfw/` (mode 0700). In the app, use **Back up**.

### 3. Install the tweaks (cable)

With the controller still connected by cable:

```bash
python3 -m u2c_customfw patch \
  --tweaks bt_xbox,bt_rumble,stick_precision,settings,fixes,cpu_rest,multi_host,fast_scan,ring_normal,battery_alerts \
  --write --accept-disclaimer
```

The CLI adds the hidden tweaks automatically: `ble_interval` and `battery_table` in every install, `bt_plain_icon`
with `bt_xbox`, and `battery_log` with `cpu_rest` (14 recipes total, including `battery_alerts`). In the app, tick the
same ten features.

The toolkit puts the controller into update mode, writes the firmware (5,682 bytes changed from stock), verifies it,
and restarts it. If update mode cannot be entered automatically: turn the controller fully off, hold **LB + RB**,
plug in the cable, and wait until the small light below the Home ring blinks white.

### 4. Pair on Mac and iPhone

After flashing, the controller advertises as **"8BitDo Ultimate 2C (X/S)"** (`045e:0b13`). If a device was paired
with the old identity, remove/"Forget This Device" and pair again.

Pairing channels are selected **at power-on**:

1. Turn the controller fully off and unplug the USB cable.
2. Hold a D-pad direction **and** press **Home** together; release both once it powers on (about 1–2 seconds).
   Holding Home after boot is the normal ~10-second shutoff, not channel selection.

| D-pad at power-on | Channel |
| --- | --- |
| Up | 1 |
| Right | 2 |
| Down | 3 |
| Left | 4 |

Hold **Pair** until the light flashes, then select the controller in the iPhone or Mac Bluetooth settings. Pair
each channel separately (for example channel 1 for Mac, channel 2 for iPhone). This controller is currently on
channel 3, which the Mac is paired to.

On macOS, enable **Game Mode** (automatic for full-screen games on recent macOS) to get the 7.5 ms BLE cadence.

### 5. Optional: controller settings

Connect by cable and open the toolkit's **Settings** tab. Changes apply immediately in RAM and are lost on
power-off/restart unless you press **Save to Controller**. L4/R4 mappings stay hidden over Bluetooth until mapped.
The saved record on this unit is still at defaults (L4/R4 unmapped).

## Verify

```bash
python3 -m u2c_customfw devices
python3 -m u2c_customfw report
```

Expected while connected by cable and Bluetooth:

```text
cable           2dc8:310a '8BitDo Ultimate 2C Wireless (WUKONG)'
bluetooth_xbox  045e:0b13 '8BitDo Ultimate 2C (X/S)'
```

The toolkit identifies the connected controller's firmware as original 1.09 with the 14 recipes above, including
`battery_alerts`, `battery_table` and `battery_log`.

## Restore stock

Any time, over cable:

```bash
cd repositories/8bitdo-ultimate-2c-toolkit
python3 -m u2c_customfw restore backup --write --accept-disclaimer   # your own full backup
python3 -m u2c_customfw restore stock  --write --accept-disclaimer   # 8BitDo original 1.09
```

The bootloader is never modified, so update mode (controller off, **LB + RB** held while plugging the cable) always
works even if the application firmware is damaged. After restoring, **Forget This Device** on iPhone/macOS and
re-pair, because they cache the old identity.

## Repository layout

| Path | What |
| --- | --- |
| `documentation/REPORT.md` | Research: Bluetooth PnP ID, HID descriptor, Apple admission, risks |
| `documentation/GUIDE.md` | Install/verify/restore for the **minimal 6-byte SN30 Pro+ patch** |
| `documentation/TEST-REPORT.md` | Hardware evidence for the minimal patch on iPhone 13 mini and Mac |
| `tools/identity_patch.py` | Minimal identity patch tool (6-byte `0x6002`, plus verified fast_scan image path) |
| `tools/gc_probe.swift` | GameController.framework control/descriptor probe |
| `tools/latency_probe.swift` | Read-only HID/GameController cadence and latency probe |
| `firmware/SHA256SUMS` | Hashes of vendor stock and minimal patched images (binaries are not committed) |

## Credits and disclaimer

The firmware building, safeguards and app come from
[arithon-f/8bitdo-ultimate-2c-toolkit](https://github.com/arithon-f/8bitdo-ultimate-2c-toolkit) (GPL-3.0-or-later).
Not affiliated with or endorsed by 8BitDo. Installing modified firmware likely voids the controller's warranty; use
at your own risk. Firmware backups, logs and vendor binaries are deliberately excluded from this repository.
