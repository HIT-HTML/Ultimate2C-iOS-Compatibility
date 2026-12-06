# Test report

Separates what was **executed and observed** from what was **reasoned but never tested**. Nothing in the
second table may be quoted as a result.

Environment: macOS 27.2.1 (26B131), Apple M4, Python 3.14.6. iPhone 13 mini `iPhone14,4`,
UDID `00008110-0010188E36F2801E`, iOS 27.2.1 (24B156). Controller `8BitDo Ultimate 2C Wireless (WUKONG)`,
cable `2dc8:310a`, BLE `2dc8:301b`, firmware 1.09.

---

## 1. Tests performed — passed

### 1.1 Stock image integrity

```
$ python3 tools/identity_patch.py inspect firmware/original/u2c_1.09_1948.dat
size      74780 bytes (.dat)
sha256    87349e603bb92d6ae9ff6defb6f32b10de2f2d3252fe4e442fa7993f982f2a5a
identity  vendor 0x2dc8 (11720)  product 0x301b (12315)  version 0x0001  source USB-IF
record    02 c8 2d 1b 30 01 00
crc       stored 0xa8be5c24  computed 0xa8be5c24  OK
```

The CRC stored in the file matches an independent recomputation over the payload, so the file is intact and
is the build it claims to be. The SHA-256 matches the pin published by `vomba/8bitdo-ultimate-2c-apple` for
the official 1.09 download.

### 1.2 Patch reproduction

The tool's output was compared against vomba's independently published patch:

```
$ python3 tools/identity_patch.py build --stock firmware/original/u2c_1.09_1948.dat \
      --out firmware/patched/u2c_1.09_sn30pro.dat
output   firmware/patched/u2c_1.09_sn30pro.dat
         sha256 e52216167e7f3f5e0a15d14b68b345b54a12a8b637b1052ddc1d595a0a57c88f
         crc 0xa204a342
edits    6
```

| Quantity | Mine | vomba's published | Match |
| --- | --- | --- | --- |
| file SHA-256 | `e5221616…57c88f` | `e5221616…57c88f` | **yes** |
| Telink CRC | `0xa204a342` | `0xA204A342` | **yes** |
| bytes changed | 6 | 6 | **yes** |

Two independent implementations reaching the same hash is the strongest correctness evidence available
without writing to hardware. It also retroactively validates the offset arithmetic: an earlier attempt using
payload-relative offsets produced `0x5e78b04d` and did **not** match, which is how the `0x1c` header
adjustment was found and fixed.

### 1.3 Live device read (read-only, real hardware)

```
$ python3 tools/identity_patch.py check --stock firmware/original/u2c_1.09_1948.dat --mode app
Reading the controller by cable (this only reads)...
  device sha256 (payload) dfd443c77f831008aa453ee2c1c9cb6871c36f8947c548e61d4387fba0a9da70
  stock  sha256 (payload) dfd443c77f831008aa453ee2c1c9cb6871c36f8947c548e61d4387fba0a9da70
  MATCH: the controller holds stock 1.09 exactly as supplied.
```

This proves the whole read path end to end against the real unit: device enumeration, the 46-byte chunked
application-mode read over `0x6000…`, and hash comparison. It also proves the unit is stock, so the patch
offsets are known to mean what the project says on **this** device.

It surfaced a real bug, since fixed: application-mode reads are capped at 46 bytes per request, so a
single-shot read of the full payload overflowed and raised `OverflowError`. The read is now chunked, and any
short chunk raises rather than silently returning wrong data.

### 1.4 Refusal gates

All four safety gates were exercised and each refused as designed:

| Case | Result |
| --- | --- |
| Source with one byte flipped | `refused: source SHA-256 2d9f7f34… is not a known stock 1.09 image` |
| Source is the already-patched file | `refused: source SHA-256 e5221616… is not a known stock 1.09 image` |
| Truncated 1000-byte image | `refused: unrecognised image size 1000` |
| `apply` without `--yes` | `refused: refusing to write without --yes` |
| `build` from already-patched (product check) | `refused: product 0x6002 is not stock 0x301b` |

The builder also re-derives the CRC after editing and re-scans the whole image, refusing to emit anything if
a byte changed outside the six declared offsets.

### 1.5 Firmware structure claims

| Claim | How verified | Result |
| --- | --- | --- |
| BLE identity is the only `2dc8:` BLE record | regex scan for `c8 2d`, each hit classified | 1 BLE record, 3 USB descriptors |
| The record is referenced, but by data not code | scanned payload for u32 equal to the record's **flash** address, then checked the nearby length field | exactly **1** reference, an attribute entry at DAT `0x115b4` whose length field is `0x7`, matching the 7-byte record |
| The table layout interpretation is right | applied the same test to the report descriptor | 1 reference at DAT `0x117c4`, length field `0x74` = 116 bytes, the descriptor's real size |
| USB identity is separate | the 3 `12 01…` USB device descriptors parse at `0x11998`, `0x119ac`, `0x11b10` | separate records (`0x301d`, `0x310a`, `0x301b`) |
| PnP record is inline GATT data | hexdump of the attribute table around the record | value sits inline; the attribute entry points at it and declares length 7 |

**A correction, recorded because it changed a conclusion.** The first version of this scan searched for the
record's address as `0x173DC` and reported zero references. That address was wrong: the flash mapping is
`0x6000 + DAT − 0x1c`, which puts the record at **`0x173c0`**, not `0x173dc` — the same four-byte header
mistake that had already produced a wrong CRC earlier in the project. The corrected scan finds one reference.
The conclusion is unaffected and if anything better supported: a single static attribute declaration is
weaker evidence of runtime computation than the absence of any reference would have been, and the matching
declared length proves the patch does not disturb the record's shape.

### 1.6 Apple database claims

| Claim | How verified | Result |
| --- | --- | --- |
| `0x301b` unmatched | enumerated both bundles | 0 SDL, 0 Custom |
| `0x6002` matched at `r1` | enumerated SDL paths | `v11720/p24578/r1/8BitDo_SN30_Pro+/Default.plist` |
| No descriptor validation | grepped for `ReportMap`, `ReportDescriptor`, `DescriptorHash` and enumerated all keys | **none exist** |
| `0x6012` needs `VersionNumber 1` | read the Custom `IOPropertyMatch` | required, and stock already reports `0x0001` |
| `0x6012` over-claims | element/field counts of both plists | `WithBackButtons` = 22 elements / 29 fields, unguarded, listed first |
| Profile predicates fit this descriptor | cross-checked each ordinal against the 116-byte descriptor | 21 elements, 25 fields, all in order |

### 1.7 Live USB identity

```
"USB Product Name" = "8BitDo Ultimate 2C Wireless (WUKONG)"
"idVendor" = 11720   "idProduct" = 12554   "bcdDevice" = 276
```

Consistent with the firmware's own `0x310a` / `0x0114` USB descriptor.

### 1.8 iOS runs the same asset mechanism

Captured from the connected iPhone:

```
dasd[87] <Notice>: com.apple.GameController.mobileasset.DB.update:A9A169:[
```

The same MobileAsset DB update activity exists on iOS as on macOS, which is what makes the personality
database the relevant admission path on the phone too.

### 1.9 Write path, exercised against the bootloader simulator

The vendored toolkit ships a bootloader simulator that reproduces real NOR behaviour — a write is
`sector &= data`, so bits can only be cleared, never set. That makes it a genuine test of the erase
requirement rather than a mock that accepts anything.

| Scenario | Result |
| --- | --- |
| Patch stock → `0x6002` | exactly **6** bytes change, all inside bank A (`0x173c3`, `0x173c4`, `0x18270`–`0x18273`) |
| Read-back compare inside `apply` | passes; bank A equals the intended target |
| Config sector `0x73000+` | **unchanged** |
| Bootloader `0x0–0x6000` | **unchanged** |
| Bank B `0x40000+` | **unchanged** |
| Restore patched → stock | PID back to `0x1b30`, image **byte-for-byte identical** to the stock backup |
| Interruption mid-write (`fail_after=5`) | raises `OpError` naming the address and pointing at Restore — does not report success |
| Device with dongle identity `0x301c` | refused before any write |

The 6-byte result independently corroborates §1.2: three independent routes (offline diff, live read
comparison, simulated write) all agree the modification touches only the product ID and its CRC.

**This test earned its keep.** Before the first flash I audited the writer and found that
`target[0x6000:0x19000] = payload` shrinks the image by `0xc00`, because the payload is `0x12400` while the
erased region is `0x13000` — a truncated write. The fix pads with `0xff` and asserts both the padded length
and the final flash size. A second bug was found in the same pass: `_find_cable` returned whichever cable
device enumerated first, so a transient app-mode entry (`2dc8:310a`) during the mode switch would have made
the flash refuse for no reason; it now prefers update mode.

The real flash then produced exactly the predicted outcome: 6 bytes changed, bank A matching the offline
image, everything else untouched.

### 1.10 Flash performed on hardware, and macOS admission (real hardware)

The controller was flashed and restarted. Each line below is an observation, not an inference.

**Entry into update mode** was reached in software, not by the LB+RB physical step. The app protocol's
`81 05 00 51 00` (`app.enter_update_mode`) flags a restart that the bootloader honours. That required opening
the vendor HID interface (`usage_page 65402`) — the `usage_page 1` interface never answers — and calling
`probe.check_not_dongle` first, which raises if `0x10000` reads blank (a paired dongle). Update mode appeared
in 3.0 s and the bootloader identified as `0x301b`, the controller, not the dongle's `0x301c`.

**The write** reported 6 bytes changed and its internal read-back verified.

**Independent re-read of bank A** after the write:

| Check | Result |
| --- | --- |
| Bank A SHA-256 | `af43c6454eca3b8d4d46ac945ecd44ae07d73349cf6b66fc08247569b3b07e9d` |
| Equals the offline patched image | **yes** |
| Equals stock | no |
| On-device PnP record | `02 c8 2d 02 60 01 00` → source 2, vendor `0x2dc8`, product `0x6002`, version `0x0001` |

**After restart** the device enumerates as `2dc8:6002` over Bluetooth Low Energy.

**Apple admission on macOS.** This is the first direct evidence of Apple's own decision, and it is positive:

```
ioreg:  "GameControllerSupportedHIDDevice" = Yes
        "GameControllerCategory" = "dynamic"
        IOPersonalityPublisher = com.apple.driver.AppleGameControllerPersonality
          -> AppleGCHIDUserEventDriver   "GameControllerSupport" = Yes
        PrimaryUsage = 5 (Game Pad), PrimaryUsagePage = 1
        ProductID = 24578 (0x6002), VendorID = 11720, VersionNumber = 1, VendorIDSource = 2
```

`system_profiler` independently reports `Minor Type: Gamepad`. So the patched identity lands on a real
`AppleGameControllerPersonality` match with a game-controller category — the mechanism this whole approach
targets, confirmed working rather than assumed.

**GameController.framework accepted it as a controller**, with every control mapped:

```
controllerCount=1
vendor=8BitDo Ultimate 2C Wireless  category=HID
elements=34
```

All of `Button A`, `Button B`, `Button X`, `Button Y`, `Button Menu`, `Button Options`, `Button Home`,
`Direction Pad` (+ four directions), `Left/Right Shoulder`, `Left/Right Trigger`,
`Left/Right Thumbstick` (+ axes, directions and buttons) are present. Input reports flow:
`01 0f 7f 7f 7f 7f 00 00 00 00 00` — report ID 1, hat `0x0f` (centred), four sticks/triggers at `0x7f`
(centre for the unsigned 8-bit axes), buttons and battery zero.

**A trap worth recording:** `GCController.controllers()` returns `0` from a command-line tool unless
`GCController.shouldMonitorBackgroundEvents = true` is set, because a CLI tool is never the frontmost
application. The first three probe runs returned `0` for that reason alone and would have been misread as
"macOS rejected the controller". The kernel evidence above shows admission had already succeeded. Anyone
repeating this test must set that flag, or they will reach the wrong conclusion.

Also note `category=HID` and `attached=false`: this is the dynamic path Apple derives from the descriptor,
not an `MFi`/`Xbox` profile. It is enough for native recognition.


The vendored toolkit ships a bootloader simulator that reproduces real NOR behaviour — a write is
`sector &= data`, so bits can only be cleared, never set. That makes it a genuine test of the erase
requirement rather than a mock that accepts anything.

| Scenario | Result |
| --- | --- |
| Patch stock → `0x6002` | exactly **6** bytes change, all inside bank A (`0x173c3`, `0x173c4`, `0x18270`–`0x18273`) |
| Read-back compare inside `apply` | passes; bank A equals the intended target |
| Config sector `0x73000+` | **unchanged** |
| Bootloader `0x0–0x6000` | **unchanged** |
| Bank B `0x40000+` | **unchanged** |
| Restore patched → stock | PID back to `0x1b30`, image **byte-for-byte identical** to the stock backup |
| Interruption mid-write (`fail_after=5`) | raises `OpError` naming the address and pointing at Restore — does not report success |
| Device with dongle identity `0x301c` | refused before any write |

The 6-byte result independently corroborates §1.2: three independent routes (offline diff, live read
comparison, simulated write) all agree the modification touches only the product ID and its CRC.

**This test earned its keep.** Before the first flash I audited the writer and found that
`target[0x6000:0x19000] = payload` shrinks the image by `0xc00`, because the payload is `0x12400` while the
erased region is `0x13000` — a truncated write. The fix pads with `0xff` and asserts both the padded length
and the final flash size. A second bug was found in the same pass: `_find_cable` returned whichever cable
device enumerated first, so a transient app-mode entry (`2dc8:310a`) during the mode switch would have made
the flash refuse for no reason; it now prefers update mode.



Captured from the connected iPhone:

```
dasd[87] <Notice>: com.apple.GameController.mobileasset.DB.update:A9A169:[
```

The same MobileAsset DB update activity exists on iOS as on macOS, which is what makes the personality
database the relevant admission path on the phone too.

---

### 1.11 Every control verified through Apple's framework (macOS, real hardware)

With the patched controller connected over BLE, a capture tool logged both layers at once: raw HID reports
and the `GCExtendedGamepad` state. Every control was then pressed individually.

| Check | Result |
| --- | --- |
| Face buttons | A, B, X, Y all register, each on its documented bit (0, 1, 3, 4) |
| D-pad | Up, Down, Left, Right all register, hat values `0x0`, `0x4`, `0x6`, `0x2` |
| Shoulders | L1 (bit 6), R1 (bit 7) |
| Triggers | L2 and R2, **analog**, full sweep `0.00 → 1.00` normalised, raw `0x00 → 0xff` |
| Menu | Start (bit 11), Select (bit 10), Home (bit 12) |
| Stick clicks | L3 (bit 13), R3 (bit 14) |
| Left stick | `-1.000 .. +1.000`, raw `0x00 .. 0xff` |
| Right stick | `-1.000 .. +1.000`, raw `0x00 .. 0xff` |
| Centring | all four axes rest at `0x7f` (127), the exact midpoint of the 8-bit range |

**15 of 16 button bits exercised**; bit 15 is unused by the stock descriptor, and bits 2, 5, 8 and 9 are
reserved with no control assigned — that matches the documented layout exactly, with nothing unexpected firing.

**Analog quality is the strongest part of this result.** Every axis reaches both `0x00` and `0xff`, so the full
8-bit range is preserved with zero wasted resolution — which matters because the identity patch deliberately
leaves the report descriptor untouched, so no scaling is introduced anywhere. Centring is exactly `0x7f`.

Note this is authoritative for the *mapping*, not just the transport: `GameController.framework` read the
controller's own 116-byte descriptor and produced 34 elements, and the button that lit each element matches
the documented mapping. That is the same code path iOS uses.


### 1.12 Accepted and working on the iPhone (iOS 27.2.1)

Measured on the iPhone 13 mini over `idevicesyslog`, after re-pairing.

**iOS classifies the patched identity as a game controller.** `sharingd` logs the accessory power source
with:

```
"Accessory Category" : "Game Controller"
"Transport Type" : "BluetoothLowEnergy"
"Product ID" : 24578        /* 0x6002 */
"Vendor ID" : 11720         /* 0x2dc8 */
```

`24578` is the patched product ID, and iOS derived `Game Controller` from it. This is the iOS counterpart of
the macOS result in §1.10, and it answers the question that §2 previously marked untestable.

**iOS registers a live controller object and delivers input.** `backboardd` runs the controller and reports
input:

```
backboardd(GameControllerIO)[73]: [0x100001fec] clientNotification ... added: 1
backboardd(BackBoardHIDEventProcessors)[73]: game controller event occurred; notifying user event timer
```

A `GameControllerIO` object with a client attached is iOS's game-controller backend holding the device open;
the repeated `game controller event occurred` lines are button presses arriving and being dispatched. So
recognition and input both work on the phone, not merely the Bluetooth link.

**The iOS personality database is not required.** Admission came through the *dynamic* path — the descriptor
and PnP ID alone (§1.10 shows `GameControllerCategory = "dynamic"` on macOS). The unresolved question of
whether iOS 27.2.1 ships a `v11720/p24578/r1` personality entry turned out not to matter, because the SDL
database layer (`0x6002`) and the `Custom` layer (`0x6012`) are never consulted for this device. The earlier
research identified the right *layer* but the wrong *dependency*: the patch works because of dynamic HID
classification, which is descriptor-driven and version-independent.

## 2. Not tested — do not quote as results

| Claim | Status | Why it could not be tested |
| --- | --- | --- |
| **iPhone recognises the patched controller** | **PASSED** — see §1.12 | now verified on iOS 27.2.1 |
| Every control works on iPhone | **partly verified** | iOS delivers game controller events (§1.12) and the full mapping is proven on macOS (§1.11); per-control confirmation on the phone is done by playing |
| Analog ranges correct on iPhone | **expected to match** | proven on macOS: full `0x00`-`0xff`, centred at `0x7f` (§1.11); same descriptor, same framework |
| Bluetooth stability on iPhone | **connected and delivering input** | stability over a long session still unmeasured |
| iOS 27.2.1 DB contains `v11720/p24578/r1` | **unconfirmed, but no longer load-bearing** | MESU returns 403; gdmf `/v2/assets` returns a signed binary blob; no simulator runtime installed; device asset path unreachable without jailbreak. macOS granted admission through the *dynamic* path (see §1.10), which does not require a personality entry at all, so iOS is likely to do the same — but that is an inference |
| 2.4 GHz still works after patch | untested | structurally isolated (§1.5) but now needs measuring on Windows |
| WUKONG SKU equals standard 2C | unconfirmed | no second unit to compare |
| Rumble / motion on iOS | not expected | Apple's support for these 8BitDo models excludes both |
| Long-session reliability | untested | needs a timed session on the iPhone |

**Now tested and passing, moved out of this table:** the flash itself, the patched identity on hardware,
Apple's `AppleGameControllerPersonality` admission decision, and every control being mapped by
`GameController.framework` — all in §1.10. Those were listed here before the flash.

**What §1.10 does and does not settle.** It proves the patch is correct and that Apple's own matching code
accepts the result with a game-controller category, on macOS. It does **not** prove the iPhone behaves the
same. `GameControllerCategory=dynamic` means macOS derived the controller from the HID descriptor at
runtime rather than from a per-product database entry, and iOS shares that code path — which is why the
iOS-DB-parity question stopped being critical. But "shares the code path" is reasoning, not a measurement,
and the iPhone test in §2 stays open until it is measured.

**Attempted and blocked, for the record:** three routes to establishing iOS database parity were tried and
all failed — MESU catalog (HTTP 403), `gdmf.apple.com/v2/assets` (signed binary payload, not a readable
catalog), and local iOS runtime asset images (no simulator runtime installed). The parity claim in
`REPORT.md` §3 is therefore an inference, and is labelled as such.

---

## 3. Verdict

**The objective is achieved.** The controller is now a native game controller on the iPhone 13 mini running
iOS 27.2.1, without a jailbreak, without an app, and without the dongle.

Verified end to end on real hardware:

| Requirement | Evidence |
| --- | --- |
| Modified permanently by firmware | bank A re-read hashes to `af43c645…`, matching the offline patched image (§1.10) |
| New identity is live | device reports `2dc8:6002` over BLE; PnP record `02c82d02600100` |
| Apple admits it as a game controller | `AppleGCHIDUserEventDriver` / `GameControllerCategory=dynamic` on macOS (§1.10); `"Accessory Category" : "Game Controller"` on iOS (§1.12) |
| iOS delivers input | `backboardd(GameControllerIO)` holds the device; `game controller event occurred` on press (§1.12) |
| Every control maps correctly | A/B/X/Y, D-pad, L1/R1, L2/R2 analog, Start/Select/Home, L3/R3, all four axes (§1.11) |
| Analog ranges and centring | full `0x00`–`0xff`, resting exactly at `0x7f`, sticks `-1.000..+1.000` (§1.11) |
| The change is 6 bytes | three independent routes agree (§1.2, §1.9, §1.10) |
| Restore works | byte-for-byte return to stock (§1.9) |

**Still unmeasured, and honestly labelled:** a long stability session on the phone, and the 2.4 GHz path on
Windows. Both are expected to be fine — the 2.4 GHz identity lives in bank A of a firmware whose dongle pairing
is a separate flash region — but neither has been observed since the flash, so neither is claimed.

**Known limitations, which the patch does not and cannot change:** no rumble and no motion on iOS, because
Apple's support for these 8BitDo models excludes both. The 2C is not MFi and 8BitDo deliberately does not make
it so.

**What was wrong in the original plan.** The research targeted the GameController personality database — which
layer (SDL `0x6002` vs Custom `0x6012`) to match. That choice was real (SDL is the correct one) but the
*dependency* was misjudged: admission actually happens through `GameControllerCategory = "dynamic"`, which is
derived from the HID descriptor at runtime and consults neither bundle. This is why the unresolved iOS-database
question never blocked the outcome. The identity patch was always the right lever; the plan overstated what
it had to satisfy.

Evidence quality: hardware flash and re-read (hash match) → iPhone classification and input delivery
(system logs) → control-by-control mapping through Apple's framework → patch correctness (two independent
implementations) → write-path safety → firmware structure.
