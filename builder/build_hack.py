#!/usr/bin/env python3
"""Build a Renegade Platinum (or similar) data pack for pokeplatinum-3ds.

You supply:
  - your own clean USA Platinum .nds
  - Drayano's Renegade Platinum .xdelta files (never shipped here)

Each distinct patch stack gets its own SD folder and save:

  sdmc:/3ds/pokeplatinum/hacks/<id>/game.pak
  sdmc:/3ds/pokeplatinum/hacks/<id>/manifest.json
  sdmc:/3ds/pokeplatinum/hacks/<id>/game.sav

Put <id> in sdmc:/3ds/pokeplatinum/game.txt to play it. See docs/ROM_HACKS.md.

Example:
  python builder/build_hack.py \\
      --rom ~/roms/platinum.nds \\
      --patch-dir ~/Downloads/RenegadePlatinum/
"""
from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

try:
    from . import extract_rom, hack_id, pack, rom_code, verify_rom, xdelta_apply
except ImportError:
    import extract_rom
    import hack_id
    import pack
    import rom_code
    import verify_rom
    import xdelta_apply


def sha1_of(path: Path) -> str:
    return verify_rom.sha1_of(path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rom", type=Path, required=True,
                        help="Clean USA Platinum .nds (Rev 0 or Rev 1)")
    parser.add_argument("--patch-dir", type=Path,
                        help="Unzipped Renegade folder (picks 4997/3541 base xdelta)")
    parser.add_argument("--patch", type=Path, action="append", default=[],
                        help="Extra xdelta to apply after the base (repeatable, in order)")
    parser.add_argument("--patched-rom", type=Path,
                        help="Already-patched .nds (still need --rom as the legal base)")
    parser.add_argument("--name", default=None,
                        help="Display label in the manifest (default from patches)")
    parser.add_argument("--id", dest="hack_id", default=None,
                        help="SD folder / game.txt id (default: from patch filenames)")
    parser.add_argument("-o", "--output", type=Path, default=None,
                        help="Output directory (default: out/hacks/<id>/)")
    parser.add_argument("--followers", type=Path,
                        help="Optional follower sprite bundle from builder/followers.py")
    parser.add_argument("--keep-work", action="store_true",
                        help="Keep the temporary patched ROM and data_pack")
    args = parser.parse_args()

    if args.patched_rom is None and args.patch_dir is None and not args.patch:
        parser.error("Provide --patch-dir and/or --patch, or --patched-rom")

    rom = args.rom.resolve()
    try:
        base_sha1 = sha1_of(rom)
    except OSError as exc:
        parser.exit(1, f"Cannot read ROM: {exc}\n")
    if base_sha1 not in verify_rom.SUPPORTED:
        parser.exit(1, "ROM is not a supported clean USA Platinum dump. "
                       "Run: python builder/verify_rom.py your.nds\n")

    work = Path(tempfile.mkdtemp(prefix="pokeplatinum-hack-"))
    patched: Path | None = None
    applied: list[Path] = []
    try:
        if args.patched_rom is not None:
            patched = args.patched_rom.resolve()
        else:
            patches: list[Path] = []
            if args.patch_dir is not None:
                patches.append(xdelta_apply.pick_renegade_base_patch(args.patch_dir, base_sha1))
            patches.extend(Path(p).resolve() for p in args.patch)
            applied = patches
            current = rom
            for i, patch in enumerate(patches):
                dest = work / f"patched-{i}.nds"
                print(f"Applying {patch.name} ...")
                try:
                    xdelta_apply.apply(current, patch, dest)
                except xdelta_apply.XdeltaError as exc:
                    parser.exit(1, f"{exc}\n")
                current = dest
            patched = current

        if args.patched_rom is not None and args.hack_id is None and args.name is None and not applied:
            # Already-patched ROM with no filename hints: need an explicit id.
            parser.exit(1, "With --patched-rom, pass --id (and optionally --name) "
                           "so the save folder is unique.\n")
        slug = hack_id.from_patches(
            applied,
            name=args.name,
            explicit=args.hack_id,
        )
        display_name = args.name or (
            " + ".join(p.stem for p in applied) if applied else slug
        )

        data_pack = work / "data_pack"
        print(f"Extracting NitroFS + code from patched ROM ...")
        try:
            extract_rom.extract(
                patched, data_pack,
                verify=False,
                base_sha1=base_sha1,
                patch_name=display_name,
                write_code=True,
            )
        except (OSError, ValueError, rom_code.RomCodeError) as exc:
            parser.exit(1, f"Extraction failed: {exc}\n")

        out = (args.output or Path("out/hacks") / slug).resolve()
        out.mkdir(parents=True, exist_ok=True)
        pak_path = out / "game.pak"
        manifest_dst = out / "manifest.json"
        game_txt = out / "game.txt"

        extra: list[tuple[int, bytes]] = []
        code_path = data_pack / "rom_code.bin"
        if code_path.is_file():
            extra.append((rom_code.PAK_ID, code_path.read_bytes()))
        if args.followers is not None:
            try:
                from . import followers, ball_sprites
            except ImportError:
                import followers
                import ball_sprites
            bundle = args.followers.read_bytes()
            followers.read_bundle(bundle)
            extra.append((followers.PAK_ID, bundle))
            try:
                narc = (data_pack / ball_sprites.NARC_PATH).read_bytes()
                extra.append((ball_sprites.PAK_ID, ball_sprites.make_file(narc)))
            except (OSError, Exception) as exc:
                print(f"No Poké Ball sprites for the follower: {exc}", file=sys.stderr)

        print(f"Packing {pak_path.name} (id={slug}) ...")
        pack.pack(data_pack, pak_path, build_id=pack.DEFAULT_BUILD_ID,
                  rom_sha1=base_sha1, supported=verify_rom.SUPPORTED, extra=extra)
        shutil.copy2(data_pack / "manifest.json", manifest_dst)
        game_txt.write_text(slug + "\n", encoding="utf-8")

        print()
        print(f"Built {display_name} (id={slug}):")
        print(f"  {pak_path}")
        print(f"  {manifest_dst}")
        print()
        print("Copy the folder onto the SD card:")
        print(f"  sdmc:/3ds/pokeplatinum/hacks/{slug}/game.pak")
        print(f"  sdmc:/3ds/pokeplatinum/hacks/{slug}/manifest.json")
        print("And put this id in the root game.txt:")
        print(f"  sdmc:/3ds/pokeplatinum/game.txt  →  {slug}")
        print(f"Saves go to hacks/{slug}/game.sav (vanilla stays platinum.sav).")
        return 0
    finally:
        if args.keep_work:
            print(f"Work dir kept at {work}", file=sys.stderr)
        else:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
