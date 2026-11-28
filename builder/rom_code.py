"""Extract ARM9 / overlay code from a Platinum .nds for rom_patches.

Packs them as a port own-file (PAK_ID 0x10000002, docs/PAK_FORMAT.md) so the
3DS runtime can lift Renegade's in-code tables and instruction patches.
Prefers ndspy (decompresses BLZ correctly); falls back to a raw header read
for uncompressed synthetic test images.
"""
from __future__ import annotations

import struct
from pathlib import Path

PAK_ID = 0x10000002
MAGIC = b"PRCD"
VERSION = 1
# file_id in the bundle: -1 arm9, -2 ovt, else overlay ID
FILE_ARM9 = -1
FILE_OVT = -2

HEADER = struct.Struct("<4sHHI")  # magic, version, count, 0
ENTRY = struct.Struct("<iII")  # file_id, offset, size

# Overlays rom_patches scrapes (battle, pokedex, rowan intro)
NEEDED_OVERLAYS = (16, 21, 73)


class RomCodeError(ValueError):
    pass


def _u32(data: bytes, off: int) -> int:
    return struct.unpack_from("<I", data, off)[0]


def extract_with_ndspy(rom_path: Path) -> dict[int, bytes]:
    try:
        import ndspy.rom
    except ImportError as exc:
        raise RomCodeError(
            "ndspy is required to extract ARM9/overlays from a real .nds. "
            "Install it with: pip install ndspy"
        ) from exc
    rom = ndspy.rom.NintendoDSRom.fromFile(str(rom_path))
    arm9 = rom.loadArm9()
    # loadArm9 returns MainCode object; .data is decompressed code
    arm9_data = bytes(arm9.data) if hasattr(arm9, "data") else bytes(arm9)
    ovt = bytes(rom.arm9OverlayTable) if rom.arm9OverlayTable is not None else b""
    files: dict[int, bytes] = {FILE_ARM9: arm9_data, FILE_OVT: ovt}
    overlays = rom.loadArm9Overlays()
    for oid in NEEDED_OVERLAYS:
        if oid in overlays:
            ov = overlays[oid]
            files[oid] = bytes(ov.data) if hasattr(ov, "data") else bytes(ov)
    return files


def extract_raw_uncompressed(rom_path: Path) -> dict[int, bytes]:
    """For synthetic test ROMs only (no BLZ)."""
    data = Path(rom_path).read_bytes()
    if len(data) < 0x60:
        raise RomCodeError("truncated NDS header")
    arm9_off, arm9_size = _u32(data, 0x20), _u32(data, 0x2C)
    ovt_off, ovt_size = _u32(data, 0x50), _u32(data, 0x54)
    if arm9_off + arm9_size > len(data) or ovt_off + ovt_size > len(data):
        raise RomCodeError("ARM9/OVT out of range")
    files = {
        FILE_ARM9: data[arm9_off:arm9_off + arm9_size],
        FILE_OVT: data[ovt_off:ovt_off + ovt_size],
    }
    # Overlay payloads via FAT file IDs in the ovt (32-byte entries)
    fat_off, fat_size = _u32(data, 0x48), _u32(data, 0x4C)
    for entry_off in range(0, ovt_size, 32):
        chunk = files[FILE_OVT][entry_off:entry_off + 32]
        if len(chunk) < 32:
            break
        oid = struct.unpack_from("<I", chunk, 0)[0]
        file_id = struct.unpack_from("<I", chunk, 24)[0]
        if oid not in NEEDED_OVERLAYS:
            continue
        if file_id * 8 + 8 > fat_size:
            continue
        start, end = struct.unpack_from("<II", data, fat_off + file_id * 8)
        if end >= start and end <= len(data):
            files[oid] = data[start:end]
    return files


def extract(rom_path: Path, *, prefer_ndspy: bool = True) -> dict[int, bytes]:
    rom_path = Path(rom_path)
    if prefer_ndspy:
        try:
            return extract_with_ndspy(rom_path)
        except RomCodeError:
            raise
        except Exception:
            # Odd test images: fall through
            pass
    return extract_raw_uncompressed(rom_path)


def make_bundle(files: dict[int, bytes]) -> bytes:
    """Build the PRCD own-file payload."""
    if FILE_ARM9 not in files or not files[FILE_ARM9]:
        raise RomCodeError("arm9 missing")
    items = sorted(files.items(), key=lambda kv: (kv[0] < 0, kv[0]))
    count = len(items)
    header_size = HEADER.size + ENTRY.size * count
    offset = header_size
    entries = []
    blobs = []
    for file_id, blob in items:
        blob = bytes(blob)
        entries.append((file_id, offset, len(blob)))
        blobs.append(blob)
        offset += len(blob)
    out = bytearray()
    out += HEADER.pack(MAGIC, VERSION, count, 0)
    for file_id, off, size in entries:
        out += ENTRY.pack(file_id, off, size)
    for blob in blobs:
        out += blob
    return bytes(out)


def parse_bundle(data: bytes) -> dict[int, bytes]:
    if len(data) < HEADER.size or data[:4] != MAGIC:
        raise RomCodeError("not a PRCD bundle")
    magic, version, count, _ = HEADER.unpack_from(data)
    if version != VERSION:
        raise RomCodeError(f"unsupported PRCD version {version}")
    files: dict[int, bytes] = {}
    for i in range(count):
        file_id, offset, size = ENTRY.unpack_from(data, HEADER.size + i * ENTRY.size)
        end = offset + size
        if end > len(data):
            raise RomCodeError("truncated PRCD entry")
        files[file_id] = data[offset:end]
    return files
