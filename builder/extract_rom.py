#!/usr/bin/env python3
"""Extract NitroFS from a verified, locally owned Pokémon Platinum ROM.

No ROM data is uploaded or changed. Output is private and must not be committed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path

try:
    from . import verify_rom
except ImportError:
    import verify_rom


def u16(data: bytes, offset: int) -> int:
    return struct.unpack_from("<H", data, offset)[0]


def u32(data: bytes, offset: int) -> int:
    return struct.unpack_from("<I", data, offset)[0]


def parse_nitrofs(data: bytes) -> list[dict]:
    """Return FAT file IDs and safe relative paths from a NitroFS image."""
    if len(data) < 0x200:
        raise ValueError("Truncated NDS header")
    fnt_off, fnt_size = u32(data, 0x40), u32(data, 0x44)
    fat_off, fat_size = u32(data, 0x48), u32(data, 0x4c)
    if not fnt_size or fnt_off < 0x200 or fnt_off + fnt_size > len(data):
        raise ValueError("Invalid FNT bounds")
    if not fat_size or fat_size % 8 or fat_off < 0x200 or fat_off + fat_size > len(data):
        raise ValueError("Invalid FAT bounds")
    fnt = data[fnt_off:fnt_off + fnt_size]
    count = fat_size // 8
    if len(fnt) < 8:
        raise ValueError("Truncated FNT root")
    dir_count = u16(fnt, 6)
    if not dir_count or dir_count * 8 > len(fnt):
        raise ValueError("Invalid FNT directory table")
    files: dict[int, str] = {}
    visited: set[int] = set()

    def walk(directory: int, prefix: tuple[str, ...]) -> None:
        idx = directory - 0xf000
        if idx < 0 or idx >= dir_count or directory in visited:
            raise ValueError("Invalid or cyclic FNT directory")
        visited.add(directory)
        off, first_id, _ = struct.unpack_from("<IHH", fnt, idx * 8)
        if off >= len(fnt):
            raise ValueError("Invalid FNT subtable offset")
        file_id = first_id
        while True:
            if off >= len(fnt):
                raise ValueError("Unterminated FNT subtable")
            kind = fnt[off]
            off += 1
            if kind == 0:
                break
            length = kind & 0x7f
            if not length or off + length > len(fnt):
                raise ValueError("Invalid FNT name")
            raw = fnt[off:off + length]
            off += length
            name = bytes(raw).decode("ascii")
            if name in (".", "..") or "/" in name or "\\" in name or ":" in name:
                raise ValueError("Unsafe FNT path")
            if kind & 0x80:
                if off + 2 > len(fnt):
                    raise ValueError("Truncated FNT directory reference")
                child = u16(fnt, off)
                off += 2
                walk(child, prefix + (name,))
            else:
                if file_id >= count or file_id in files:
                    raise ValueError("Invalid or duplicate file ID")
                files[file_id] = "/".join(prefix + (name,))
                file_id += 1

    walk(0xf000, ())
    result = []
    for file_id in sorted(files):
        start, end = struct.unpack_from("<II", data, fat_off + file_id * 8)
        if end < start or end > len(data):
            raise ValueError("Invalid FAT file extent")
        result.append({"id": file_id, "path": files[file_id], "size": end - start,
                       "offset": start})
    return result


def manifest_text(rom_sha1: str, entries: list[dict], *,
                  patched_sha1: str | None = None,
                  patch_name: str | None = None) -> str:
    """manifest.json: legal-base SHA-1, optional hack metadata, file index."""
    body: dict = {"rom_sha1": rom_sha1,
                  "files": [{"id": e["id"], "path": e["path"], "size": e["size"]}
                            for e in entries]}
    if patched_sha1 is not None:
        body["patched"] = True
        body["patched_sha1"] = patched_sha1
    if patch_name:
        body["patch_name"] = patch_name
    return json.dumps(body, indent=2) + "\n"


def extract(rom: Path, output: Path, *, verify: bool = True,
            base_sha1: str | None = None,
            patch_name: str | None = None,
            write_code: bool = False) -> list[dict]:
    """Extract NitroFS. `rom_sha1` in the manifest is the legal base dump.

    For a Renegade-patched image: pass verify=False and base_sha1= the
    vanilla SHA-1 that was patched; the packer then still accepts the pack.
    """
    data = rom.read_bytes()
    image_sha1 = hashlib.sha1(data).hexdigest()
    if verify and image_sha1 not in verify_rom.SUPPORTED:
        raise ValueError("Unsupported ROM: run builder/verify_rom.py first")
    if base_sha1 is not None:
        if base_sha1 not in verify_rom.SUPPORTED:
            raise ValueError("base_sha1 must be a supported clean USA Platinum dump")
        rom_sha1 = base_sha1
        patched_sha1 = image_sha1 if image_sha1 != base_sha1 else None
    else:
        rom_sha1 = image_sha1
        patched_sha1 = None
    entries = parse_nitrofs(data)  # Validate all metadata before writing.
    output = output.resolve()
    if output == rom.resolve() or output in rom.resolve().parents:
        raise ValueError("Output must not overwrite the ROM")
    if any(e["path"] == "manifest.json" for e in entries):
        raise ValueError("ROM file would collide with manifest.json")
    for entry in entries:
        target = (output / entry["path"]).resolve()
        if not target.is_relative_to(output):
            raise ValueError("Unsafe output path")
        target.parent.mkdir(parents=True, exist_ok=True)
        start = entry["offset"]
        target.write_bytes(data[start:start + entry["size"]])
    manifest = [{"id": e["id"], "path": e["path"], "size": e["size"]}
                for e in entries]
    output.mkdir(parents=True, exist_ok=True)
    (output / "manifest.json").write_text(
        manifest_text(rom_sha1, entries, patched_sha1=patched_sha1, patch_name=patch_name),
        encoding="utf-8")
    if write_code:
        try:
            from . import rom_code
        except ImportError:
            import rom_code
        bundle = rom_code.make_bundle(rom_code.extract(rom))
        (output / "rom_code.bin").write_bytes(bundle)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rom", type=Path, help="Your own verified Platinum .nds")
    parser.add_argument("-o", "--output", type=Path, default=Path("data_pack"))
    parser.add_argument("--no-verify", action="store_true",
                        help="Allow a patched image (use with --base-sha1)")
    parser.add_argument("--base-sha1",
                        help="SHA-1 of the clean ROM that was patched (stored in the pack)")
    parser.add_argument("--patch-name", help="Label stored in manifest.json (e.g. Renegade Platinum)")
    parser.add_argument("--code", action="store_true",
                        help="Also write rom_code.bin (ARM9/overlays for rom_patches)")
    args = parser.parse_args()
    try:
        files = extract(args.rom, args.output, verify=not args.no_verify,
                        base_sha1=args.base_sha1, patch_name=args.patch_name,
                        write_code=args.code)
    except (OSError, ValueError, UnicodeError) as exc:
        parser.exit(1, f"Extraction failed: {exc}\n")
    print(f"Extracted {len(files)} files to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
