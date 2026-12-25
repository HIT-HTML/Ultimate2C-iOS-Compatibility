# Install and restore (minimal SN30 Pro+ patch)

> This guide covers the original **minimal** 6-byte patch. The controller's current firmware is the U2C Firmware
> Toolkit Xbox Series X|S recipe (with rumble, settings, multi-host, etc.); this project tracks upstream toolkit
> v1.4.1. See the [README](../README.md) for the current installation and restore steps.

The change is **6 bytes**: Bluetooth product ID `0x301b` → `0x6002`, plus the 4-byte update CRC that guards it.

**Status: applied and verified.** This controller already runs the patch. It is recognised by iPhone 13 mini on
iOS 27.2.1 as a native game controller, and every control has been verified through Apple's framework — see
`documentation/TEST-REPORT.md` §1.10–§1.12. This document is the record of how, kept so the change can be
reproduced on another unit or reverted.

Two things are **not** verified: a long stability session on the phone, and the 2.4 GHz path on Windows.

---

## Before you start

Confirm the baseline. If this does not print `MATCH`, stop.

```bash
cd ~/Projects/Ultimate2C-iOS-Compatibility
python3 tools/identity_patch.py check --stock firmware/original/u2c_1.09_1948.dat --mode app
```

It reads the controller and compares it against the stock image. It writes nothing. A `MATCH` line means the
unit really is stock 1.09 and the offsets in the patch mean what this project says they mean.

Connect the controller **by cable** for this, since app mode is read over USB.

---

## Install

```bash
python3 tools/identity_patch.py apply --stock firmware/original/u2c_1.09_1948.dat --yes
```

Then follow the steps below, which matter as much as the flash:

1. **Unplug the cable.** Turn the controller off.
2. **On the iPhone:** Settings → Bluetooth → tap the info button next to the controller → **Forget This
   Device**. This is required — iOS caches the old identity, and without forgetting it the phone will keep
   using what it already knows.
3. **Re-pair:** hold **Pair** (or Home + right on the D-pad for the second channel) until the light flashes,
   then select it on the iPhone.
4. **Test** in the order given in §4 below.

If you are normally on channel 1 (Mac) and channel 2 (iPhone), re-pair only the channel you are changing.

---

## Verify

Run each check and write down the result separately. These are independent claims and should not be collapsed
into "it works".

| # | Check | Pass looks like | Result on this unit |
| --- | --- | --- | --- |
| 1 | Recognition | iOS treats it as a game controller, not a generic input device | **PASS** — iOS logs `"Accessory Category" : "Game Controller"` |
| 2 | Face buttons | A, B, X, Y each produce the right one | **PASS** — bits 0, 1, 3, 4 |
| 3 | D-pad | all 8 directions, no wrong direction, no sticking | **PASS** — hat `0x0`/`0x4`/`0x6`/`0x2` |
| 4 | Sticks | both register, full deflection, centre near zero | **PASS** — `0x00`–`0xff`, rest at `0x7f` |
| 5 | Shoulders | L1 and R1 | **PASS** — bits 6, 7 |
| 6 | Triggers | L2 and R2, proportional, full travel | **PASS** — analog `0.00`–`1.00` |
| 7 | Menu | Start, Select, Home | **PASS** — bits 11, 10, 12 |
| 8 | Analog accuracy | stick extremes reach the ends; rest value near centre | **PASS** — full 8-bit range, no scaling |
| 9 | Stability | no drops over a sustained session | not measured |
| 10 | 2.4 GHz | still works on Windows with the dongle | not measured |

Checks 1–8 were performed through Apple's own `GameController` framework, which reads the controller's
116-byte descriptor exactly as iOS does, so they are evidence about the mapping and not just the transport.

If **Recognition** fails on another unit, do not proceed to the rest. The `0x6012` fallback in `REPORT.md` §3
is **not** expected to help: admission happens through Apple's dynamic HID path, driven by the descriptor,
not through the personality database, so a DB-entry fallback addresses a dependency that turned out not to
exist. Restore and report it instead.

---

## Restore stock

Any time, for any reason, including if the controller misbehaves:

```bash
python3 tools/identity_patch.py restore --stock firmware/original/u2c_1.09_1948.dat --yes
```

Then **Forget This Device** on the iPhone and re-pair, because the phone is holding the patched identity.

Stock is also recoverable without this tool:

- **8BitDo's own updater** with `firmware/original/u2c_1.09_1948.dat` — the official file, hash-verified.
- **Full flash backup:** `firmware/backups/controller-stock-v109.bin` (512 KB, mode 600, deliberately outside
  Git). SHA-256 `75b1ad1118e0feb0e84777b6a540fc6154d8c8c44b1ddf726d0ed782a8780163`.

### If the controller will not respond

The patch never touches the bootloader (`0x0–0x5000`), so update mode is always available:

1. Turn the controller fully off.
2. Hold **LB + RB** and plug in the cable.
3. The small light below the Home ring blinks white — it is in update mode.
4. Run the restore, or 8BitDo's updater.

That path does not depend on the firmware that was modified, which is why this modification is recoverable
even if the application area were corrupted.

---

## Files

| Path | What |
| --- | --- |
| `firmware/original/u2c_1.09_1948.dat` | official stock 1.09, `87349e60…f2a5a` |
| `firmware/patched/u2c_1.09_sn30pro.dat` | patched image, `e5221616…57c88f` |
| `firmware/backups/controller-stock-v109.bin` | full 512 KB flash, outside Git |
| `tools/identity_patch.py` | the tool |
| `documentation/REPORT.md` | research, reasoning, risks |
| `documentation/TEST-REPORT.md` | what was actually tested, and what was not |
