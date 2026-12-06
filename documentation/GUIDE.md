# Install and restore

The change is **6 bytes**: Bluetooth product ID `0x301b` → `0x6002`, plus the 4-byte update CRC that guards it.
Read `documentation/REPORT.md` first, particularly §3 — iPhone acceptance is **not yet proven**.

**Nothing here has been done to your controller yet.**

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

| # | Check | Pass looks like |
| --- | --- | --- |
| 1 | Recognition | iOS treats it as a game controller, not a generic input device |
| 2 | Face buttons | A, B, X, Y each produce the right one |
| 3 | D-pad | all 8 directions, no wrong direction, no sticking |
| 4 | Sticks | both register, full deflection, centre near zero |
| 5 | Shoulders | L1 and R1 |
| 6 | Triggers | L2 and R2, proportional, full travel |
| 7 | Menu | Start, Select, Home |
| 8 | Analog accuracy | stick extremes reach the ends; rest value near centre |
| 9 | Stability | no drops over a sustained session |
| 10 | 2.4 GHz | still works on Windows with the dongle |

If **Recognition** fails, do not proceed to the rest. Try the `0x6012` fallback in `REPORT.md` §3, and if that
also fails, restore and report it — that outcome would mean the mechanism assumption is wrong, which is
useful information and not a failure of the controller.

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
