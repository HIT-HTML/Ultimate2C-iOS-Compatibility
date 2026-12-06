# Ultimate 2C on iPhone — research and implementation report

Scope: make an **8BitDo Ultimate 2C Wireless (WUKONG)** behave as a native Bluetooth game controller on an
**iPhone 13 mini / iOS 27.2.1**, with no jailbreak, no app, no dongle. This document separates what was
**verified on hardware** from what is **inferred**.

Target unit: `2dc8:310a` by cable, `bcdDevice 276` (0x0114), product string `8BitDo Ultimate 2C Wireless (WUKONG)`.
Bluetooth identity `2dc8:301b`, firmware 1.09.

---

## 1. What was discovered

### 1.1 The controller announces itself with a GATT PnP ID

Apple does not decide what a Bluetooth gamepad is from its report descriptor. It reads the **Device
Information Service PnP ID**, GATT characteristic `0x2a50`. This controller's record sits at absolute
file offset (`DAT`) `0x113DC` in firmware 1.09:

```
02 c8 2d 1b 30 01 00
│  └─┬─┘ └─┬─┘ └─┬─┘
│  vendor  product version
│  0x2dc8  0x301b  0x0001
└── VendorIDSource = 2 (USB-IF)
```

**Verified:** this is the only Bluetooth identity record in the image. A byte scan finds `2dc8`+PID pairs at
three USB device descriptors (DAT `0x11998` → `2dc8:301d`, `0x119ac` → `2dc8:310a`, DAT `0x11b10` →
`2dc8:301b`) and one BLE record. The USB descriptors are **separate structures**, so changing the Bluetooth
record cannot alter wired or 2.4 GHz identity.

**Verified:** the record is inline data in the GATT attribute table, and it is referenced from **exactly one**
place: a table entry at DAT `0x115b4` whose declared length field (DAT `0x115ac`) is `0x00000007` — precisely
the 7-byte PnP record. The same structure holds the report descriptor, referenced once at DAT `0x117c4` with
declared length `0x74` (116 bytes, matching the descriptor's real size), so the table layout
`marker(2) · length(u32) · value-address(u32) · type-address(u32)` is confirmed by two independent entries.

That single reference is an attribute *declaration* pointing at static data, not code that builds the value.
The product ID is therefore a stored constant that the GATT server serves as-is; it is never computed at
runtime, so patching the bytes changes what the controller reports. The declared length stays 7, so the
record's shape is unchanged.

### 1.2 Apple's admission is identity → profile, and never looks at the descriptor

Apple's GameController stack, installed as a MobileAsset database, matches in two layers:

| Layer | Key | Role |
| --- | --- | --- |
| `AppleGameControllerPersonality.kext` | `VendorID` / `ProductID` / `ProductIDArray` | decides whether the device is a controller at all |
| `GameControllers-SDL.bundle` | directory path `v<vid>/p<pid>/r<rev>` | supplies the element mapping |
| `GameControllers-Custom.bundle` | `Info.plist` → `IOPropertyMatch{VendorID,ProductID,VersionNumber}` | alternative match layer, then `Personalities:[…]` |

**Verified by exhaustive search:** no file in either bundle contains a report-descriptor hash,
`ReportMap`, `DescriptorHash`, or any descriptor digest. The profiles reference HID usages *symbolically*
(`UsageType` ordinals, `UsagePage`, `Usage`), not byte layouts. **Apple therefore never verifies that the
device's descriptor matches the profile's model.** Only the identity and the declared element predicates
have to line up.

Stock PID `0x301b` appears in **neither** layer — 0 SDL entries, 0 Custom entries. That is the entire reason
this pad pairs but is never given a game-controller category.

### 1.3 Two identities Apple already supports fit this pad

| PID | Product | Where it matches | Fit |
| --- | --- | --- | --- |
| `0x6002` | SN30 Pro+ | SDL `v11720/p24578/r1` | **exact**, no version change |
| `0x6012` | Ultimate 2.4G | Custom, needs `VersionNumber 1` | works, but over-claims |

Both are 8BitDo products **Apple officially supports on iPhone** since iOS 16.3 — confirmed by 8BitDo's
March 20 2023 announcement covering SN30 Pro, SN30 Pro for Android, **SN30 Pro+**, Pro 2, **Ultimate 2.4G**
and Lite SE ([The Verge](https://theverge.com/2023/3/20/23648568/8bitdo-game-controllers-apple-iphone-ipad-mac-tv-compatibility),
[MacRumors](https://macrumors.com/2023/03/20/8bitdo-controllers-apple-devices),
[Engadget](https://engadget.com/8bitdo-controllers-now-work-with-apple-devices-163657954.html)). This matters:
the target identity is not an arbitrary spoof, it is a product Apple documents as an iPhone controller.

**Chosen: `0x6002` (SN30 Pro+).** Its profile has 21 Elements and 25 GamepadEventFields, and every one lands
on this pad's own descriptor in order:

| Apple field | Match | This pad's meaning |
| --- | --- | --- |
| `leftx/lefty/rightx/righty` | 2/0, 2/1, 2/2, 2/3 | LX, LY, RX, RY |
| `righttrigger` / `lefttrigger` | 2/4 Accelerator, 2/5 Brake | RT then LT — matches stock byte order |
| `a,b,x,y` | 1/0, 1/1, 1/3, 1/4 | A, B, X, Y |
| `leftshoulder`/`rightshoulder` | 1/6, 1/7 | L1, R1 |
| `guide`/`start`/`back` | 1/10, 1/11, 1/12 | Home, Menu, Options |
| `leftstick`/`rightstick` | 1/13, 1/14 | L3, R3 |
| `dpad` | 3/0 | hat switch |

`UsageTypeIndex` is an ordinal *within a usage type*, not an absolute HID usage ID — verified against this
descriptor, where UsageType 2 index 4 is `Accelerator` (`0xc4`) and index 5 is `Brake` (`0xc5`).

**Rejected `0x6012`:** its Custom entry lists `WithBackButtons.plist` first. That file declares **22 elements
and 29 fields** with **no matching guard**, so it would over-claim back paddles and a fourth face button the
2C does not have. `0x6002` claims only what exists.

### 1.4 The patch is six bytes

Because the identity alone drives admission, the whole modification is the product ID plus the update
integrity CRC:

| Offset | Before | After | Meaning |
| --- | --- | --- | --- |
| `0x113DF` | `0x1b` | `0x02` | PnP product ID, low byte |
| `0x113E0` | `0x30` | `0x60` | PnP product ID, high byte |
| `0x1228C`–`0x1228F` | `24 5c be a8` | `42 a3 04 a2` | Telink CRC-32 of the payload |

Product version stays `0x0001`, which is exactly what the `r1` profile expects. **Nothing else changes** —
not the report descriptor, not the report layout, not calibration, not the bootloader, not the USB identity.

---

## 2. Most promising approach

**Approach B: change the Bluetooth PnP product ID to `0x6002` and nothing else.**

The reasoning is unusually clean, because §1.2 and §1.3 together show the entire gap is one identifier:

1. The pad already sends a standard HID gamepad report over a standard descriptor, with every control Apple's
   profile expects, in the expected order.
2. Apple already ships a profile for a physically similar 8BitDo pad whose element predicates match this
   descriptor 1:1.
3. Apple decides admission purely on identity, and never cross-checks the descriptor.
4. Therefore supplying the missing identity is sufficient, and any change to the report path is unnecessary
   risk.

Consequence for the required outcomes: every analog value is read by Apple's profile **exactly as the stock
firmware already produces it** — unsigned 8-bit, full 0–255 logical range, factory calibration untouched.
There is no repacking, so no resolution loss and no range remapping. That directly serves the "correct analog
ranges/calibration" requirement in a way no other approach can.

### Why the alternatives lose

| Approach | What it is | Why not chosen |
| --- | --- | --- |
| **A** — 8BitDo 1.06-beta | vendor beta firmware with iOS support | Not on 8BitDo's servers (1.09/1.06 are the only published builds for type 75, and no iOS build exists). Distributed only via untrusted file hosts, confirmed in the Reddit thread. Multiple reports of stick resolution collapsing from ~1200 to ~50 counts. Unavailable and a quality regression. |
| **C** — full Xbox Series X\|S patch | 870-byte patch, replaces report descriptor, repacks reports | Strongest *macOS* evidence and adds rumble, but rewrites the entire report path, so every control's correctness is re-derived rather than inherited. Its own documentation never demonstrates iOS game-controller recognition — the iPhone evidence is connection and multihost channel bonding only. Highest risk for the requirement that actually matters here. |
| **D** — nothing / accept no iOS | — | Fails the goal. |

Approach B is also the only one with an **independent third-party reproduction**: `vomba/8bitdo-ultimate-2c-apple`
reached the same `0x6002` identity patch, and my byte-for-byte rebuild reproduces its published CRC
`0xA204A342` and file SHA-256 exactly (§4).

---

## 3. Confirmed vs uncertain

### Confirmed on this machine or this hardware

- Stock identity `2dc8:301b`, version `0x0001`, from both the firmware image and live `ioreg`.
- The PnP record is the only BLE identity in the image, and the one reference to it is a static GATT
  attribute declaration — never a runtime computation.
- USB descriptors are separate records, so 2.4 GHz / wired identity is structurally unaffected.
- No report-descriptor validation exists anywhere in Apple's GameController DB.
- `0x301b` is absent from both match layers; `0x6002` is present at `v11720/p24578/r1`.
- The SN30 Pro+ profile's 25 event fields all map onto this descriptor's usage ordinals.
- The 6-byte patch is correct: CRC verifies, and it reproduces vomba's independent result exactly.
- The tool's refusal gates all fire (unknown baseline, already-patched, truncated, write without `--yes`).
- The tool's **read path works on the real unit**: the live app-mode read of `0x6000…` hashed identically to
  the supplied stock `.dat`.
- Full 512 KB stock flash backup exists outside Git and is hash-recorded.
- iOS runs the same `com.apple.GameController.mobileasset.DB.update` mechanism as macOS.
- Apple and 8BitDo officially document SN30 Pro+ (and Ultimate 2.4G) as iPhone controllers since iOS 16.3.

### Uncertain — not proven, and must not be presented as proven

- **iOS 27.2.1 accepting the patched identity on an iPhone.** This is the central unproven claim. It is a
  strong inference from the mechanism, not a demonstration. No write has occurred, so there is no device
  evidence either way.
- **iOS DB content parity with macOS.** The Mac's DB is `_ContentVersion 10.5.2`. The iOS asset catalog
  could not be read: MESU returns 403, the gdmf catalog returns a signed binary blob, and iOS exposes no
  readable asset path (no simulator runtime is installed, and the device's asset directory is not reachable
  without a jailbreak). The `v11720/p24578/r1` entry is present on macOS and *expected* on iOS.
- **WUKONG-SKU equivalence.** This special edition reports stock `0x301b` like the standard 2C, which
  supports equivalence, but no second WUKONG unit was compared.
- **2.4 GHz behaviour after the patch.** Structurally isolated (§1.1), but not measured, because measuring it
  requires the flash.
- **Whether iOS resolves `0x6002` or `0x6012`** if parity differs from macOS. `0x6002` is the better fit and
  the safer first attempt; `0x6012` is the fallback.
- **Rumble and motion.** Apple's iOS controller support for these 8BitDo models does not include rumble or
  motion control ([The Verge](https://theverge.com/2023/3/20/23648568/8bitdo-game-controllers-apple-iphone-ipad-mac-tv-compatibility),
  [MacRumors](https://macrumors.com/2023/03/20/8bitdo-controllers-apple-devices)). The goal's required control
  list does not include them, but they should be expected absent.
- **Long-term BLE stability** under gaming load.

### On approach adaptation for macOS

Yes — `arithon-f/8bitdo-ultimate-2c-toolkit` is already **macOS-native** (IOKit HID transport via ctypes, no
dependencies), and is reused here directly. `vomba/8bitdo-ultimate-2c-apple` is cross-platform Python and its
patch is reproduced exactly. `JehuAlv/Pad8Lab` is Windows-only (.NET/WPF/Win32 HID) and is not adaptable
without a rewrite; `jgus-org/8bitdo-2c-re-flake` supplies the protocol documentation, not a tool.

---

## 4. Proposed implementation

```
firmware/original/u2c_1.09_1948.dat
        │  sha256 87349e60…f2a5a   74780 bytes, CRC 0xa8be5c24 (verified)
        │
        ├─ tools/identity_patch.py build
        ▼
firmware/patched/u2c_1.09_sn30pro.dat
           sha256 e5221616…57c88f   CRC 0xa204a342 (verified)
           6 bytes differ, all declared (§1.4)
```

This output is **byte-identical in intent and in CRC** to vomba's independently published patch, which is the
strongest available cross-check that the toolchain is right.

The patch is applied by writing the payload to bank A. Recovery is restoring bank A from the stock `.dat`
or from the full flash backup.

### Tool

`tools/identity_patch.py` — no dependencies, reuses the vendored toolkit's proven IOKit transport and
protocols.

| Command | Effect | Touches hardware |
| --- | --- | --- |
| `inspect <img>` | identity, CRC, verdict | no |
| `build --stock … --out …` | emit patched image, list diffs | no |
| `diff <a> <b>` | byte diff with per-byte meaning | no |
| `check --stock …` | read device, verify all gates | **read only** |
| `apply --stock … --yes` | install | write — **gated off in this build** |
| `restore --stock … --yes` | restore stock | write — **gated off in this build** |

The writer is deliberately left refusing. Every read-side gate passes today; enabling the write is a separate
deliberate step, so a mis-typed command cannot flash the controller.

---

## 5. Risks and recovery

| Risk | Likelihood | Mitigation | Recovery |
| --- | --- | --- | --- |
| iPhone still does not admit it | moderate | the central unproven claim (§3); test before trusting | restore stock |
| Unit bricks / boots nothing | low — 6 bytes, no bootloader involvement | bootloader lives at `0x0–0x5000`, never written | update mode (LB+RB on plug-in) still works; flash bank A |
| Entry into update mode is what fails | low | `check` verifies the device answers before any write | cable update mode is independent of firmware |
| 2.4 GHz behaviour changes | low — separate USB descriptors | 2.4 GHz identity is a different structure | restore stock |
| Analog feel changes | very low — no data-path change | only the identity bytes move | restore stock |
| Wrong unit / wrong firmware flashed | none by design | stock SHA-256 gate + live-read gate | — |

Recovery layers, strongest first:

1. **Stock `.dat` reflash** — firmware 1.09 from 8BitDo's own server, hash-verified. Restores bank A.
2. **Full 512 KB flash backup** — `firmware/backups/controller-stock-v109.bin`, mode 600, kept outside Git.
3. **8BitDo official updater** — independent of this toolchain.

Because the modification is 6 bytes in bank A and never touches the bootloader, the update-mode path used to
apply it is also the path used to undo it. There is no state in which the controller cannot be reflashed by
cable.

---

## 6. Next steps needing physical interaction or approval

1. **Approve or decline the flash.** This is the only blocked item. Everything before it is complete and
   verified.
2. **On approval:** `apply --yes`, then remove the controller from the iPhone's Bluetooth list and re-pair so
   the new PnP ID is read.
3. **Verify on the iPhone**, in this order — recording each separately, since they are independent claims:
   1. Does iOS list it as a game controller (Settings → Bluetooth, and a GameController-aware app)?
   2. Do all 16 inputs register: A/B/X/Y, D-pad, both sticks, L1/R1, L2/R2, Start/Select/Home?
   3. Are sticks full-range and centred — spot-check endpoints and rest values?
   4. Is the connection stable across a sustained session?
4. **Verify 2.4 GHz still works** with the dongle on Windows.
5. **If iOS still refuses**, try the `0x6012` fallback before concluding the approach is wrong.
6. **Restore stock** with `restore --yes` and confirm the device re-pairs normally.

Nothing above requires further research. It requires your decision.
