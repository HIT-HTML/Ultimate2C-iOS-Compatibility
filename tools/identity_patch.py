#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""
identity_patch.py - identify, audit, and (only with --apply) rewrite the Bluetooth PnP identity of an
8BitDo Ultimate 2C Wireless, so Apple's GameController stack gives it its own supported personality.

Why an identity change and nothing else
---------------------------------------
Apple decides what a Bluetooth HID pad is from its Device Information Service PnP ID (GATT 0x2a50). That
record carries vendor, product and version. If that triple matches a product Apple already supports, Apple
loads that product's personality from the GameController MobileAsset DB and maps the raw report bytes the
pad actually sends. The personality files contain no report-descriptor hash, so Apple never verifies the
descriptor: only the identity and the element predicates in the profile matter.

Stock identity 2dc8:301b appears in neither the SDL nor the Custom bundle, so the pad pairs but is given no
game-controller category. Target identity 2dc8:6002 (SN30 Pro+) is an 8BitDo product Apple has supported
since iOS 16.3, and its profile's element predicates land on this pad's own descriptor in order, so every
reported value is read exactly as the stock firmware already sends it. Nothing else in the firmware moves.

Safety
------
* Works on the image, not the device: build/verify run on a .dat or a flash image with no hardware.
* Every write is gated on: exact stock SHA-256 of the source, the original bytes at each edited offset,
  the computed Telink CRC matching after the edit, and the result differing from stock only at the offsets
  this tool declares.
* --apply additionally requires the live device to identify as an Ultimate 2C and to read back byte for
  byte the stock image supplied, so a wrong or already-patched unit is refused rather than written.
* Banks outside the patched range, calibration, the update record, and the bootloader are never touched.

Usage
-----
  # offline: build and check the patched image
  python3 identity_patch.py build --stock u2c_1.09_1948.dat --out u2c_1.09_sn30pro.dat

  # inspect any image, and diff two
  python3 identity_patch.py inspect u2c_1.09_1948.dat
  python3 identity_patch.py diff u2c_1.09_1948.dat u2c_1.09_sn30pro.dat

  # on hardware (refuses unless every gate passes)
  python3 identity_patch.py check   --stock u2c_1.09_1948.dat
  python3 identity_patch.py apply   --stock u2c_1.09_1948.dat --yes
  python3 identity_patch.py restore --stock u2c_1.09_1948.dat --yes
"""
from __future__ import annotations

import argparse
import hashlib
import struct
import sys
import zlib
from dataclasses import dataclass
from pathlib import Path

# --------------------------------------------------------------------------------------------- constants

DAT_HEADER = 0x1C          # .dat header: 7 little-endian u32
DAT_PAYLOAD = 0x6000       # flash address the payload loads at
DAT_CRC = 0x1228C          # Telink CRC of the .dat, relative to the file start
DAT_CRC_SIZE = 4

U2C_VID = 0x2DC8
STOCK_PID = 0x301B
TARGET_PID = 0x6002        # SN30 Pro+: SDL v11720/p24578/r1
TARGET_NAME = "8BitDo SN30 Pro+"

# Absolute .dat offset of the GATT PnP ID record (payload 0x113DC + 0x1C). Layout:
#   [0] VendorIDSource [1:3] VendorID LE [3:5] ProductID LE [5:7] ProductVersion LE
PNP_RECORD = 0x113DC
PNP_VID_SRC = PNP_RECORD + 0
PNP_VID = PNP_RECORD + 1
PNP_PID = PNP_RECORD + 3
PNP_VER = PNP_RECORD + 5
PNP_LEN = 7

KNOWN_STOCK_SHA256 = {
    # firmware 1.09 (2025-03-13), from 8BitDo's update server, 74780 bytes
    "87349e603bb92d6ae9ff6defb6f32b10de2f2d3252fe4e442fa7993f982f2a5a",
}
# a whole-flash image is 512 KB and holds the .dat payload at 0x6000; a .dat is 74780 bytes
DAT_SIZE = 74780
FLASH_SIZE = 0x80000


class Refused(Exception):
    """A gate failed. Nothing was written."""


# --------------------------------------------------------------------------------------------- image work

def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def telink_crc(dat: bytes) -> int:
    """The CRC 8BitDo's updater stores at DAT_CRC over the payload; verified against stock 1.09."""
    return (~zlib.crc32(dat[DAT_HEADER:DAT_CRC])) & 0xFFFFFFFF


def is_flash(img: bytes) -> bool:
    return len(img) >= FLASH_SIZE and img[0:4] == b"\x0b\x00\x00\x00" or (len(img) == FLASH_SIZE)


def to_dat_view(img: bytes) -> bytes:
    """Return a .dat-shaped image. A full flash dump is converted by lifting 0x6000.. to the payload area and
    stamping the 28-byte header from the update record bank, so one code path handles both."""
    if len(img) == DAT_SIZE:
        return img
    if len(img) == FLASH_SIZE:
        header_addr = 0x6000 - DAT_HEADER
        hdr = bytearray(img[header_addr:0x6000])
        payload = img[0x6000:0x6000 + (DAT_SIZE - DAT_HEADER)]
        dat = bytes(hdr) + payload
        if len(dat) != DAT_SIZE:
            raise Refused("flash image is not 512 KB or does not contain a 1.09-sized payload at 0x6000")
        return dat
    raise Refused(f"unrecognised image size {len(img)} (expected {DAT_SIZE} for a .dat or {FLASH_SIZE} for a flash dump)")


@dataclass(frozen=True)
class Identity:
    source: int | None
    vendor: int
    product: int
    version: int

    def __str__(self) -> str:
        src = "USB-IF" if self.source == 2 else ("Bluetooth SIG" if self.source == 1 else f"{self.source!r}")
        return f"vendor {self.vendor:#06x} ({self.vendor})  product {self.product:#06x} ({self.product})  version {self.version:#06x}  source {src}"


def parse_identity(dat: bytes) -> tuple[Identity, bytes]:
    rec = dat[PNP_RECORD:PNP_RECORD + PNP_LEN]
    if len(rec) != PNP_LEN:
        raise Refused("PnP record is short: this is not an Ultimate 2C 1.09 image")
    source = rec[0]
    vendor = struct.unpack_from("<H", rec, 1)[0]
    product = struct.unpack_from("<H", rec, 3)[0]
    version = struct.unpack_from("<H", rec, 5)[0]
    return Identity(source, vendor, product, version), rec


def build_patched(dat: bytes, pid: int = TARGET_PID) -> tuple[bytes, list[tuple[int, int, int]]]:
    """Return (patched .dat, diffs) where diffs are (offset, old, new) over the whole file, CRC excluded."""
    if len(dat) != DAT_SIZE:
        raise Refused(f"source is {len(dat)} bytes, not a 1.09-sized .dat ({DAT_SIZE})")
    ident, _ = parse_identity(dat)
    if ident.vendor != U2C_VID:
        raise Refused(f"vendor {ident.vendor:#06x} is not 8BitDo ({U2C_VID:#06x}); refusing to relabel another vendor's pad")
    if ident.product != STOCK_PID:
        raise Refused(
            f"product {ident.product:#06x} is not stock {STOCK_PID:#06x}. This tool only moves a stock pad to "
            f"{pid:#06x}; an already-patched or unrecognised unit is left alone."
        )
    if ident.version != 0x0001:
        raise Refused(f"PnP version {ident.version:#06x} is not the stock 0x0001; Apple's 0x6002 profile expects r1")

    out = bytearray(dat)
    struct.pack_into("<H", out, PNP_PID, pid)
    crc = telink_crc(bytes(out))
    struct.pack_into("<I", out, DAT_CRC, crc)
    patched = bytes(out)

    diffs = [(i, dat[i], patched[i]) for i in range(DAT_SIZE) if dat[i] != patched[i]]
    allowed = {PNP_PID, PNP_PID + 1, DAT_CRC, DAT_CRC + 1, DAT_CRC + 2, DAT_CRC + 3}
    stray = [d for d in diffs if d[0] not in allowed]
    if stray:
        raise Refused(f"edit escaped its declared range at {[hex(d[0]) for d in stray]}: refusing to emit the image")
    if struct.unpack_from("<I", patched, DAT_CRC)[0] != telink_crc(patched):
        raise Refused("CRC does not verify after the edit")
    return patched, diffs


def verify_stock(dat: bytes) -> None:
    if len(dat) != DAT_SIZE:
        raise Refused(f"source is {len(dat)} bytes, not a 1.09-sized .dat ({DAT_SIZE})")
    got = sha256(dat)
    if got not in KNOWN_STOCK_SHA256:
        raise Refused(
            f"source SHA-256 {got} is not a known stock 1.09 image. Refusing: patching an unknown baseline "
            f"would write offsets that mean something else on this firmware."
        )
    if struct.unpack_from("<I", dat, DAT_CRC)[0] != telink_crc(dat):
        raise Refused("source CRC is wrong, so this image is damaged or not the file it claims to be")


def describe_diffs(diffs: list[tuple[int, int, int]]) -> str:
    rows = []
    for off, old, new in diffs:
        if PNP_PID <= off < PNP_PID + 2:
            what = "PnP product ID byte %d" % (off - PNP_PID)
        elif DAT_CRC <= off < DAT_CRC + DAT_CRC_SIZE:
            what = "Telink CRC byte %d" % (off - DAT_CRC)
        else:
            what = "UNDECLARED"
        rows.append(f"    0x{off:06X}  {old:#04x} -> {new:#04x}  {what}")
    return "\n".join(rows)


# --------------------------------------------------------------------------------------------- device work

def _toolkit():
    """Import the vendored macOS toolkit (IOKit HID transport + boot protocol)."""
    root = Path(__file__).resolve().parent.parent / "repositories" / "8bitdo-ultimate-2c-toolkit"
    if not (root / "u2c_customfw").is_dir():
        raise Refused(f"toolkit not found at {root}")
    sys.path.insert(0, str(root))
    from u2c_customfw import protocol, transport                     # noqa: E402
    from u2c_customfw.protocol import app, boot                      # noqa: E402
    return protocol, transport, app, boot


def _find_cable(transport, want_boot: bool = False):
    """Locate the controller by cable. App mode is 2dc8:310a, update mode 2dc8:3208.

    Update mode is preferred when it is present: both can briefly enumerate together while the controller
    finishes switching, and returning app mode for a flash would make the caller refuse for no good reason."""
    found = {}
    for d in transport.list_devices():
        if d.vendor == U2C_VID and d.product in (0x310A, 0x3208):
            found.setdefault(d.product, d)
    if want_boot or 0x3208 in found:
        return found.get(0x3208)
    return found.get(0x310A)


def read_device_image(transport, app, boot, mode: str) -> bytes:
    dev = _find_cable(transport)
    if dev is None:
        raise Refused("no Ultimate 2C found by cable. Connect it with the cable, then retry.")
    if mode == "boot":
        if dev.product != 0x3208:
            raise Refused("the controller is not in update mode. Turn it off, then hold LB+RB while plugging the cable in.")
        ch = transport.open_channel(dev, 0)
        try:
            who = boot.identify(ch)
            if who != boot.CONTROLLER_ID:
                raise Refused(f"bootloader identifies as {who!r}, not a 2C ({boot.CONTROLLER_ID:#06x}); not writing")
            return boot.read(ch, 0x6000, DAT_SIZE - DAT_HEADER)
        finally:
            ch.close()
    if dev.product != 0x310A:
        raise Refused("unexpected USB product; expected the controller by cable in app mode")
    # App mode answers at most 46 bytes per request, so the payload is read in chunks.
    ch = transport.open_channel(dev, 0x81)
    need = DAT_SIZE - DAT_HEADER
    out = bytearray()
    try:
        if hasattr(app, "open_session"):
            app.open_session(ch)
        while len(out) < need:
            k = min(46, need - len(out))
            chunk = app.read(ch, DAT_PAYLOAD + len(out), k)
            if not chunk or len(chunk) != k:
                raise Refused(f"short read at {DAT_PAYLOAD + len(out):#x}: got {len(chunk or b'')} of {k} bytes")
            out += chunk
    finally:
        ch.close()
    return bytes(out)


# --------------------------------------------------------------------------------------------- commands

def cmd_inspect(a) -> int:
    img = Path(a.image).read_bytes()
    dat = to_dat_view(img)
    ident, rec = parse_identity(dat)
    print(f"file      {a.image}")
    print(f"size      {len(img)} bytes ({'flash dump' if len(img) == FLASH_SIZE else '.dat'})")
    print(f"sha256    {sha256(img)}")
    print(f"identity  {ident}")
    print(f"record    {rec.hex(' ')}")
    stored = struct.unpack_from("<I", dat, DAT_CRC)[0]
    calc = telink_crc(dat)
    print(f"crc       stored {stored:#010x}  computed {calc:#010x}  {'OK' if stored == calc else 'MISMATCH'}")
    verdict = {
        STOCK_PID: "stock 1.09 - not admitted by Apple (0x301b has no personality)",
        TARGET_PID: f"patched to {TARGET_NAME} - Apple-supported identity",
    }.get(ident.product, "unrecognised identity")
    print(f"verdict   {verdict}")
    return 0


def cmd_build(a) -> int:
    src = Path(a.stock).read_bytes()
    dat = to_dat_view(src)
    verify_stock(dat)
    patched, diffs = build_patched(dat, a.pid)
    out = Path(a.out)
    out.write_bytes(patched)
    out.chmod(0o644)
    print(f"source   {a.stock}")
    print(f"         sha256 {sha256(src)}")
    print(f"output   {out}")
    print(f"         sha256 {sha256(patched)}")
    print(f"         crc {telink_crc(patched):#010x}")
    print(f"edits    {len(diffs)}")
    print(describe_diffs(diffs))
    print("\nNothing was written to a controller. Review, then use 'check' before 'apply'.")
    return 0


def cmd_diff(a) -> int:
    x = to_dat_view(Path(a.a).read_bytes())
    y = to_dat_view(Path(a.b).read_bytes())
    if len(x) != len(y):
        raise Refused("images differ in size")
    diffs = [(i, x[i], y[i]) for i in range(len(x)) if x[i] != y[i]]
    for label, p in (("a", a.a), ("b", a.b)):
        b = Path(p).read_bytes()
        print(f"{label}  {p}\n   sha256 {sha256(b)}")
    print(f"\n{len(diffs)} differing byte(s)")
    if diffs:
        print(describe_diffs(diffs))
    return 0


def cmd_check(a) -> int:
    src = Path(a.stock).read_bytes()
    dat = to_dat_view(src)
    verify_stock(dat)
    patched, diffs = build_patched(dat, a.pid)
    protocol, transport, app, boot = _toolkit()
    print("Reading the controller by cable (this only reads)...")
    live = read_device_image(transport, app, boot, a.mode)
    expect = dat[DAT_HEADER:]
    got = live[:DAT_SIZE - DAT_HEADER]
    print(f"  device sha256 (payload) {sha256(got)}")
    print(f"  stock  sha256 (payload) {sha256(expect)}")
    if got == expect:
        print("  MATCH: the controller holds stock 1.09 exactly as supplied.")
    elif got == patched[DAT_HEADER:]:
        print("  MATCH: the controller already holds this patched image; nothing to do.")
    else:
        raise Refused("the controller's firmware does not match the supplied stock image, so it was not written")
    print(f"\nReady. The patch is {len(diffs)} byte(s):")
    print(describe_diffs(diffs))
    print("\nNothing was written. Re-run with 'apply --yes' to install.")
    return 0


def cmd_apply(a) -> int:
    if not a.yes:
        raise Refused("refusing to write without --yes (this rewrites the controller's firmware)")
    src = Path(a.stock).read_bytes()
    dat = to_dat_view(src)
    verify_stock(dat)
    patched, diffs = build_patched(dat, a.pid)
    if a.dry_run:
        print("dry run: gates passed, nothing written")
        print(describe_diffs(diffs))
        return 0
    # The payload is the .dat minus its 28-byte header, and it lands at flash 0x6000.
    return _write(dat, patched, a, what=f"identity {a.pid:#06x}")


def cmd_restore(a) -> int:
    if not a.yes:
        raise Refused("refusing to write without --yes")
    src = Path(a.stock).read_bytes()
    dat = to_dat_view(src)
    verify_stock(dat)
    return _write(dat, dat, a, what="stock 1.09")


# --------------------------------------------------------------------------------------------- the writer
#
# Mirrors the vendored toolkit's hardware-proven stream (ops/plan.apply):
#   erase the whole of bank A (0x6000-0x19000, 4 KB sectors), then write the payload in 46-byte chunks with
#   param = 0x12400, then read the whole app area back and compare before declaring success. The erase is
#   required, not optional: the PID's high byte goes 0x30 -> 0x60, and NOR flash can only clear bits, so
#   0x30 cannot be rewritten to 0x60 without erasing the sector it lives in.

def _write(dat: bytes, patched: bytes, a, what: str) -> int:
    protocol, transport, app_mod, boot = _toolkit()
    from u2c_customfw.firmware import image           # noqa: E402
    from u2c_customfw.ops import plan as plan_mod      # noqa: E402

    backup_path = Path(__file__).resolve().parent.parent / "firmware" / "backups" / "controller-stock-v109.bin"
    if not backup_path.is_file():
        raise Refused(f"no full flash backup at {backup_path}; refusing to write without one")
    backup = backup_path.read_bytes()
    if len(backup) != image.FLASH_SIZE:
        raise Refused("the backup is not a full 512 KB flash image")

    dev = _find_cable(transport)
    if dev is None:
        raise Refused("no Ultimate 2C found by cable")
    if dev.product != 0x3208:
        raise Refused(
            "the controller is not in update mode. Turn it fully off, then hold LB + RB and plug in the cable "
            "until the light below the Home ring blinks white. Nothing was written."
        )
    ch = transport.open_channel(dev, 0)
    try:
        # Identity and provenance gates, using the toolkit's own checks.
        if boot.identify(ch) != boot.CONTROLLER_ID:
            raise Refused("the device in update mode is not an Ultimate 2C bootloader; nothing was written")
        if boot.kind(ch) != "controller":
            raise Refused("the device in update mode is not the controller; nothing was written")
        if boot.read(ch, 0, image.BOOT_END) != backup[:image.BOOT_END]:
            raise Refused("this device's update-mode code differs from the backup, so it is not the unit this "
                          "project is verified against. Nothing was written.")
        mac = image.MAC_SECTOR
        if not image.same_unit(boot.read(ch, mac, image.SECTOR), backup[mac:mac + image.SECTOR]):
            raise Refused("the backup is from a different controller (its address differs). Nothing was written.")

        # No staged update may be pending, or it would overwrite this on the next start.
        try:
            pending = ch and _pending_update(boot, ch, backup)
        except Exception as e:                                    # noqa: BLE001
            raise Refused(f"could not rule out a pending firmware update ({e}). Nothing was written.") from e
        if pending:
            raise Refused("a firmware update is pending on this controller and could replace what is written at "
                          "the next start. Start the controller normally once, then retry. Nothing was written.")

        # The unit must currently hold the stock image this patch is defined against.
        cur = boot.read(ch, image.BASE, image.APP_SIZE)
        if cur != backup[image.BASE:image.APP_END]:
            raise Refused("the controller's firmware does not match the verified stock backup. It may be another "
                          "version or already modified; nothing was written. Use 'verify' to inspect it.")

        target = bytearray(image.FLASH_SIZE)
        # The payload is 0x12400 but the erased app region is 0x13000. Pad with 0xff rather than assigning the
        # short payload straight into the longer slice, which would shrink the bytearray by the 0xc00 difference.
        padded = patched[DAT_HEADER:] + b"\xff" * (image.APP_SIZE - image.BANK_A_SIZE)
        if len(padded) != image.APP_SIZE:
            raise Refused(f"internal error: payload padding gave {len(padded):#x}, expected {image.APP_SIZE:#x}")
        target[image.BASE:image.APP_END] = padded
        if len(target) != image.FLASH_SIZE:
            raise Refused("internal error: target image is not full size; nothing was written")
        diff = sum(x != y for x, y in zip(cur, target[image.BASE:image.APP_END]))
        print(f"Writing {what}: {diff} byte(s) change in bank A.")
        print("Do not unplug the controller until this finishes.")

        def progress(label, done, total):
            pct = min(100, done * 100 // max(total, 1))
            print(f"\r  {label} {pct:3d}%", end="", flush=True)

        plan = plan_mod.Plan(bytes(target), True, [], diff, what)
        plan_mod.apply(ch, plan, progress)
        print("\n  read-back verified: the controller now holds exactly the intended image.")
    finally:
        ch.close()

    print("\nDone. Unplug the cable and turn the controller off, then:")
    print("  1. On the iPhone: Settings > Bluetooth > the controller > Forget This Device.")
    print("  2. Hold Pair to re-pair. iOS caches the old identity, so this step is required.")
    print("  3. Test recognition first, then each control, using documentation/GUIDE.md.")
    return 0


def _pending_update(boot, ch, backup: bytes) -> bool:
    """Whether a firmware update is staged and could replace this write at the next start.

    Uses the toolkit's own definition (ops/probe.pending_update): the 52-byte record at 0x3F000 holds the
    staged update's magic at +0x18 and its length at +0x20. Zero or blank in both means nothing is staged.
    An earlier version of this function guessed from the version byte at +0x0c, which reads 0x6d for this
    firmware but says nothing about whether an update is queued."""
    rec = boot.read(ch, 0x3F000, 0x24)
    return any(f not in (bytes(4), b"\xff" * 4) for f in (rec[0x18:0x1C], rec[0x20:0x24]))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="8BitDo Ultimate 2C Bluetooth identity tool")
    sub = p.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("build", help="build the patched image offline")
    b.add_argument("--stock", required=True)
    b.add_argument("--out", required=True)
    b.add_argument("--pid", type=lambda s: int(s, 0), default=TARGET_PID)
    b.set_defaults(fn=cmd_build)

    i = sub.add_parser("inspect", help="describe an image and its identity")
    i.add_argument("image")
    i.set_defaults(fn=cmd_inspect)

    d = sub.add_parser("diff", help="diff two images")
    d.add_argument("a")
    d.add_argument("b")
    d.set_defaults(fn=cmd_diff)

    for name, fn, help_ in (("check", cmd_check, "read the device and verify every gate"),
                            ("apply", cmd_apply, "write the patch (gated, needs --yes)"),
                            ("restore", cmd_restore, "write stock back (gated, needs --yes)")):
        s = sub.add_parser(name, help=help_)
        s.add_argument("--stock", required=True)
        s.add_argument("--pid", type=lambda x: int(x, 0), default=TARGET_PID)
        s.add_argument("--mode", choices=("app", "boot"), default="boot")
        s.add_argument("--yes", action="store_true")
        if name == "apply":
            s.add_argument("--dry-run", action="store_true")
        s.set_defaults(fn=fn)

    a = p.parse_args(argv)
    try:
        return a.fn(a)
    except Refused as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
