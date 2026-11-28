#ifndef POKEPLATINUM_PORT_ROM_PATCHES_H
#define POKEPLATINUM_PORT_ROM_PATCHES_H

/*
 * ROM hacks of Platinum (Renegade Platinum and others on the US ROM) are
 * mostly new NitroFS files, which the pack already carries. They also change
 * a few tables kept in ARM9/overlays (map headers, shops, TMs) and a handful
 * of instructions (shiny odds, obedience, type chart, Rowan intro).
 *
 * At startup RomPatches_Apply() reads the PRCD own-file from the pack
 * (builder/rom_code.py, docs/PAK_FORMAT.md), finds each registered table and
 * copies the ROM's bytes over the C table, and scrapes known instructions.
 * With a vanilla pack (no PRCD) nothing changes.
 *
 * Adapted from SilasMayes/pokeplatinum-thor's port/rom_patches (same approach).
 */

#include <nitro.h>
#include <string.h>

#ifdef __cplusplus
extern "C" {
#endif

#define ROM_FILE_ARM9 (-1)
#define ROM_FILE_OVT  (-2)

typedef struct RomPatchesInfo {
    BOOL applied;
    BOOL modified;
    BOOL renegadePlatinum;
    int shinyThreshold;
    int obeyAllBadges;
    BOOL extraType;
    int extraTypePokedexIcon;
    u16 introSpecies;
    int tablesChanged;
} RomPatchesInfo;

void RomPatches_Apply(void);
const RomPatchesInfo *RomPatches_Info(void);

const u8 (*RomPatches_TypeChart(const u8 (*vanillaChart)[3]))[3];

void RomPatches_RegisterTable(const char *name, void *table, size_t size, int file, u32 hint, const char *group);

#define ROM_PATCHES_TABLE(table, file, hint, group) \
    static void __attribute__((constructor)) RomPatchesRegister_##table(void) \
    { \
        RomPatches_RegisterTable(#table, (void *)(table), sizeof(table), (file), (hint), (group)); \
    }

#define ROM_PATCHES_TABLE_COPY(type, table, file, hint, group) \
    static type table##_rom[sizeof(table) / sizeof(type)]; \
    static void __attribute__((constructor)) RomPatchesRegister_##table(void) \
    { \
        memcpy(table##_rom, table, sizeof(table)); \
        RomPatches_RegisterTable(#table, (void *)table##_rom, sizeof(table), (file), (hint), (group)); \
    }

#ifdef __cplusplus
}
#endif

#endif /* POKEPLATINUM_PORT_ROM_PATCHES_H */
