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

**Upstream tracked: toolkit v1.4.1** (tag `v1.4.1`, commit `c41a5a1`, 2026-12-25). This controller is still flashed
with the **v1.3.0** build of the recipe. Under v1.4.1 it is recognised as firmware 1.09, but reported as an older
install with an update available (v1.3 stick filter and old ring code). The v1.4.1 reinstall has **not** been flashed.

## Latest toolkit update (v1.4.1)

Changes from v1.3.0 that affect this project:

- **Finer stick movement rewritten.** `stick_precision` now follows the stick with a 12-step margin instead of only
  lowering the original limit to 14. v1.3 firmware is still recognised as `stick_precision@1.3` and is marked
  older/update-available. New optional alternative: `stick_raw` (unfiltered).
- **Fixes can stay combined or be split.** `fixes` still installs both parts, or you can choose `idle_sticks`
  (sticks keep the controller awake) and `idle_reconnect` (full reconnect search and restart on unplug) separately.
  This recipe keeps combined `fixes`.
- **OTA block is now a separate hidden tweak.** `ota_block` is added automatically with any Home-ring recipe. v1.3
  had the same edit inside `fixes`; v1.4.1 reports 15 recipe keys for this recipe instead of 14.
- **Battery alerts breathe instead of blink.** The ring breathes while charging and at 6% or less; the motors pulse
  at 1% (about 30 minutes), every 5 minutes. v1.3's blinking ring code remains on this controller until reinstalled.
- **New optional controls.** Home hold time (`home_hold`, `--home-hold`, `--home-restart`) and one controller name
  for every mode (`--name`; the app's Controller name box is visible again). Neither is used by this recipe.
- No change to the recipe choices here: Xbox Series X|S identity, Bluetooth rumble, settings, four pairing channels,
  fast scan, processor rest and restore commands stay the same. The latest app requires macOS 14 or later.

## What the recipe does

| Feature | Status on this controller |
| --- | --- |
| Native Xbox Series X\|S identity over Bluetooth (`045e:0b13`, name "8BitDo Ultimate 2C (X/S)") | Verified on Mac (HID descriptor hash matches Xbox descriptor; GameController reports Xbox One, SDL3 reports Xbox Series X) |
| Rumble over Bluetooth | Verified on Mac over BLE (direct HID reports + `SDL_RumbleGamepad`; motor physically audible; still to confirm in iPhone games) |
| Game Mode input cadence on Mac | Verified: **7.5 ms / 133 Hz** with Game Mode on, versus 15 ms / 107 Hz off |
| Finer stick movement | Current flash has v1.3's `stick_precision` (threshold 20 → 14 of 4096): full 0–65535 stick range seen; slow-aim stepping not measured. v1.4.1's margin-12 filter is not yet flashed or measured here |
| Controller settings (dead zones, stick/trigger ranges, L4/R4 mapping, vibration strength, idle timeout, button layout) | Verified over cable: setting vibration to 0 silenced rumble, reloading defaults restored it |
| Several Bluetooth devices (4 pairing channels) | Record present and valid; controller is on channel 3. Physical power-on switching not yet tested |
| Fixes + Processor rest + battery log | Installed (`fixes` combined); battery log parsed (3 power-ons, 14 min, 14.98 ms logged interval) |
| Battery level (measured table) | Installed; firmware read 100%, 4236 mV by cable. Full-discharge accuracy not tested |
| Battery alerts | v1.3 blinking version installed; physical alerts not yet triggered/observed. v1.4.1's breathing ring (≤6%) and 1% motor pulses are not yet flashed or tested |
| Bluetooth firmware update closed (`ota_block`) | Present and hidden: v1.3 included the edit in `fixes`; v1.4.1 installs and reports it separately |
| iPhone / iOS | Original 6-byte patch verified on iPhone 13 mini (iOS 27.2.1). The current Xbox identity recipe is Mac-verified; iPhone re-pairing and in-game rumble are not yet re-tested |

Not installed: `ble_fast` (7.5 ms request is ignored by Apple and drains more battery), `cable_360` (keeps the
Settings tab working over cable), `bt_rumble_long`, ring dimming, `stick_raw`, `home_hold`, and the v1.4.1 refresh of
`stick_precision`/ring code.

## Installation (recommended: U2C Firmware Toolkit recipe)

### Requirements

- **8BitDo Ultimate 2C Wireless** on stock firmware **1.09**, with a USB data cable.
- A Mac running **macOS 14 or later** for the latest toolkit. iPhone pairing happens after flashing.
- Python 3.12+ if using the command line, or the toolkit app / Homebrew package.

### 1. Get the toolkit

Use the [upstream releases](https://github.com/arithon-f/8bitdo-ultimate-2c-toolkit/releases) app, or install via
Homebrew, or clone the source tracked by this project:

```bash
mkdir -p repositories
git clone https://github.com/arithon-f/8bitdo-ultimate-2c-toolkit.git repositories/8bitdo-ultimate-2c-toolkit
cd repositories/8bitdo-ultimate-2c-toolkit
git checkout v1.4.1
```

If the clone already exists: `git fetch --tags && git checkout v1.4.1`. Tag `v1.4.1` (`c41a5a1`) is the version
checked for this update; this controller was originally flashed from `v1.3.0` plus two docs-only commits (`4e89649`).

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
with `bt_xbox`, `battery_log` with `cpu_rest`, and `ota_block` with any Home-ring recipe — **10 visible + 5 hidden =
15 recipes total**. In the app, keep the matching choices and untick **Xbox 360 controller over cable** and
**Dimmer LEDs** (both on by default), plus **Home hold time**, **Unfiltered stick movement** and **Faster Bluetooth
input**; **Sticks keep it awake** + **Faster reconnect** together are the `fixes` above.

The latest command builds a different image from the installed v1.3.0 build: offline comparison shows **805 bytes
changed versus the v1.3.0 build**, and **5,554 bytes changed versus stock** in the 77,824-byte app image (2,782 in the
74,752-byte stock payload + 2,772 in the appended region). Reinstalling writes these v1.4.1 updates.

The toolkit puts the controller into update mode, writes the firmware, verifies it, and restarts it. If update mode
cannot be entered automatically: turn the controller fully off, hold **LB + RB**, plug in the cable, and wait until
the small light below the Home ring blinks white.

### 4. Pair on Mac and iPhone

After flashing, the controller advertises as **"8BitDo Ultimate 2C (X/S)"** (`045e:0b13`). If a device was paired
with the old identity or you changed its Bluetooth name, remove/"Forget This Device" and pair again.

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
Over Bluetooth, the battery level can take up to 3 minutes to appear.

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

`report` shows the firmware state from the newest backup (stock on this unit); for live state, use the app's
**Firmware** tab. With the current v1.3.0 install, v1.4.1 recognises the controller as original 1.09 with all ten
visible tweaks and five hidden ones, but marks it **older / update available** because `stick_precision` is the v1.3
form. After reinstalling the tweaks with v1.4.1, it reads as current.

The minimal fast_scan patch tool remains compatible: under toolkit v1.4.1,
`tools/identity_patch.py` rebuilds `firmware/patched/u2c_1.09_sn30pro_fastscan.dat` byte-for-byte.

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
| `tools/identity_patch.py` | Minimal identity patch tool (6-byte `0x6002`, plus verified fast_scan image path; still byte-identical under toolkit v1.4.1) |
| `tools/gc_probe.swift` | GameController.framework control/descriptor probe |
| `tools/latency_probe.swift` | Read-only HID/GameController cadence and latency probe |
| `firmware/SHA256SUMS` | Hashes of vendor stock and minimal patched images (binaries are not committed) |

## Credits and disclaimer

The firmware building, safeguards and app come from
[arithon-f/8bitdo-ultimate-2c-toolkit](https://github.com/arithon-f/8bitdo-ultimate-2c-toolkit) (GPL-3.0-or-later),
tracked here at **v1.4.1**. Not affiliated with or endorsed by 8BitDo. Installing modified firmware likely voids the
controller's warranty; use at your own risk. Firmware backups, logs and vendor binaries are deliberately excluded
from this repository.
