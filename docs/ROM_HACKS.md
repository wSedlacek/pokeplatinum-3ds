# ROM hacks (Renegade Platinum) on pokeplatinum-3ds

The 3DS port runs **pret's C**, not the ROM's ARM binaries. A binary hack like
**Renegade Platinum** is mostly new NitroFS data (Pokémon, trainers, text) plus
a few changes inside ARM9/overlays (Fairy type chart, shiny odds, shops, TMs,
map headers, Rowan intro).

This project never ships ROMs or Drayano's patches. You apply them yourself.

## What you need

- A clean **Pokémon Platinum (USA)** dump (Rev 0 or Rev 1) — `python builder/verify_rom.py your.nds`
- Drayano's **Renegade Platinum** release (unzipped), with `RenegadePlatinum4997.xdelta` or `3541`
- [xdelta3](https://github.com/jmacd/xdelta) on your PATH (`brew install xdelta`)
- [ndspy](https://pypi.org/project/ndspy/) for ARM9/overlay extraction (`pip install ndspy`)

## Build a hack pack (CLI)

```sh
# Base Renegade only → id "renegade"
python builder/build_hack.py \
  --rom /path/to/platinum.nds \
  --patch-dir /path/to/RenegadePlatinum/

# Base + another xdelta → id like "renegade-speedup"
python builder/build_hack.py \
  --rom /path/to/platinum.nds \
  --patch-dir /path/to/RenegadePlatinum/ \
  --patch /path/to/SpeedUpPatch.xdelta

# Force the folder name
python builder/build_hack.py --rom ... --patch-dir ... --id my-nuzlocke
```

Each build writes `out/hacks/<id>/`:

- `game.pak`
- `manifest.json`
- `game.txt` (contains `<id>`, for copying to the SD root)

## Install on the SD card

```
sdmc:/3ds/pokeplatinum/
  platinum3ds.pak              # vanilla (optional)
  manifest.json
  platinum.sav
  game.txt                     # active game: platinum | <id>
  hacks/
    renegade/
      game.pak
      manifest.json
      game.sav                 # created on first save
    renegade-speedup/
      game.pak
      manifest.json
      game.sav
```

| `game.txt` | Pack | Save |
|---|---|---|
| *(missing)*, `platinum`, or `vanilla` | `platinum3ds.pak` | `platinum.sav` |
| `<id>` (e.g. `renegade`) | `hacks/<id>/game.pak` | `hacks/<id>/game.sav` |

Different patch stacks → different `<id>` → different saves. Switch by editing
`game.txt` and restarting.

Legacy flat files (`renegade3ds.pak` / `renegade.sav` in the root) still work
when `game.txt` says `renegade` and `hacks/renegade/` is missing.

## What the port lifts from the patched ROM

After NitroFS is loaded, `RomPatches_Apply()` reads the `PRCD` own-file and:

- copies map headers, shop stocks, Game Corner prizes, and TM/HM move map from ARM9 when they differ
- reads shiny threshold, “obey with N badges”, Fairy (type 9) type chart, and Rowan intro species from known instruction sites

Speed-up patches that only change text/HP bar code are **not** carried over (use the port's own SPEED / instant options instead).

## Credits

- Drayano — Renegade Platinum
- Approach adapted from [SilasMayes/pokeplatinum-thor](https://github.com/SilasMayes/pokeplatinum-thor)'s `rom_patches`
