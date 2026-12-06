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



Captured from the connected iPhone:

```
dasd[87] <Notice>: com.apple.GameController.mobileasset.DB.update:A9A169:[
```

The same MobileAsset DB update activity exists on iOS as on macOS, which is what makes the personality
database the relevant admission path on the phone too.

---

## 2. Not tested — do not quote as results

| Claim | Status | Why it could not be tested |
| --- | --- | --- |
| **iPhone recognises the patched controller** | **untested** | requires a write, which is gated behind approval |
| Every control works on iPhone | untested | depends on recognition |
| Analog ranges correct on iPhone | untested | depends on recognition |
| Bluetooth stability on iPhone | untested | depends on recognition |
| iOS 27.2.1 DB contains `v11720/p24578/r1` | **unconfirmed** | MESU returns 403; gdmf `/v2/assets` returns a signed binary blob; no simulator runtime installed; device asset path unreachable without jailbreak |
| 2.4 GHz still works after patch | untested | structurally isolated (§1.5) but requires the flash to measure |
| WUKONG SKU equals standard 2C | unconfirmed | no second unit to compare |
| Rumble / motion on iOS | not expected | Apple's support for these 8BitDo models excludes both |
| Long-session reliability | untested | needs the patch installed |

**Attempted and blocked, for the record:** three routes to establishing iOS database parity were tried and
all failed — MESU catalog (HTTP 403), `gdmf.apple.com/v2/assets` (signed binary payload, not a readable
catalog), and local iOS runtime asset images (no simulator runtime installed). The parity claim in
`REPORT.md` §3 is therefore an inference, and is labelled as such.

---

## 3. Verdict

The modification itself is **verified correct**: the patch is byte-exact against independent prior work, the
integrity CRC is valid, the target is a real Apple-supported controller identity, every refusal gate works,
the tool's read path is proven on the physical device, and the write path writes exactly 6 bytes and restores
to stock byte-for-byte against a NOR-accurate simulator.

The outcome — a working native controller on the iPhone — is **not verified**, and cannot be until the
controller is flashed and re-paired. Every claim above that depends on the flash appears in §2.

Evidence quality ranking, strongest first: patch correctness (two independent implementations, matching
hash) → write-path safety (round-trip byte-for-byte, interruption and dongle cases refused) → firmware
structure (direct byte inspection, single attribute reference with matching declared length) → Apple matching
(enumerated from the installed database) → live device read (real hardware, matching hash) → iOS acceptance
(**none — this is the open question**).
