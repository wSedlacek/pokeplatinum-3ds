/* Tables and instructions of ROM hacks; see include/rom_patches.h */
#include "rom_patches.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <nitro.h>

#include "constants/species.h"
#include "nitro_port_fs.h"

#define PAK_ROM_CODE_ID 0x10000002u

#define PRCD_MAGIC_0 'P'
#define PRCD_MAGIC_1 'R'
#define PRCD_MAGIC_2 'C'
#define PRCD_MAGIC_3 'D'
#define PRCD_VERSION 1
#define PRCD_FILE_ARM9 (-1)
#define PRCD_FILE_OVT  (-2)

typedef struct RomFile {
    BOOL loaded;
    u8 *data;
    u32 size;
} RomFile;

#define MAX_OVERLAYS 130

static RomFile sArm9;
static RomFile sOverlayTable;
static RomFile sOverlays[MAX_OVERLAYS];
static u8 *sBundle;
static u32 sBundleSize;

static BOOL LoadBundle(void)
{
    u32 size = NitroPort_PakOwnFileSize(PAK_ROM_CODE_ID);
    if (size < 12) {
        return FALSE;
    }
    sBundle = (u8 *)malloc(size);
    if (sBundle == NULL) {
        return FALSE;
    }
    if (!NitroPort_PakOwnFileRead(PAK_ROM_CODE_ID, 0, sBundle, size)) {
        free(sBundle);
        sBundle = NULL;
        return FALSE;
    }
    if (sBundle[0] != PRCD_MAGIC_0 || sBundle[1] != PRCD_MAGIC_1
        || sBundle[2] != PRCD_MAGIC_2 || sBundle[3] != PRCD_MAGIC_3) {
        free(sBundle);
        sBundle = NULL;
        return FALSE;
    }
    if (sBundle[4] != PRCD_VERSION || sBundle[5] != 0) {
        free(sBundle);
        sBundle = NULL;
        return FALSE;
    }
    sBundleSize = size;
    return TRUE;
}

static BOOL BundleEntry(int fileId, u8 **dataOut, u32 *sizeOut)
{
    u16 count;
    u32 i;
    if (sBundle == NULL) {
        return FALSE;
    }
    count = (u16)(sBundle[6] | (sBundle[7] << 8));
    for (i = 0; i < count; i++) {
        const u8 *ent = sBundle + 12 + i * 12;
        s32 id = (s32)(ent[0] | (ent[1] << 8) | (ent[2] << 16) | (ent[3] << 24));
        u32 offset = ent[4] | (ent[5] << 8) | (ent[6] << 16) | ((u32)ent[7] << 24);
        u32 size = ent[8] | (ent[9] << 8) | (ent[10] << 16) | ((u32)ent[11] << 24);
        if (id == fileId && offset + size <= sBundleSize) {
            *dataOut = sBundle + offset;
            *sizeOut = size;
            return TRUE;
        }
    }
    return FALSE;
}

static void LoadFile(RomFile *file, int fileId)
{
    u8 *data;
    u32 size;
    file->loaded = TRUE;
    if (!BundleEntry(fileId, &data, &size)) {
        return;
    }
    /* Borrow the bundle's bytes (freed with the bundle after Apply). */
    file->data = data;
    file->size = size;
}

static const RomFile *GetFile(int file)
{
    if (file == ROM_FILE_ARM9) {
        if (!sArm9.loaded) {
            LoadFile(&sArm9, PRCD_FILE_ARM9);
        }
        return &sArm9;
    }
    if (file == ROM_FILE_OVT) {
        if (!sOverlayTable.loaded) {
            LoadFile(&sOverlayTable, PRCD_FILE_OVT);
        }
        return &sOverlayTable;
    }
    if (file < 0 || file >= MAX_OVERLAYS) {
        return NULL;
    }
    if (!sOverlays[file].loaded) {
        LoadFile(&sOverlays[file], file);
    }
    return &sOverlays[file];
}

static u32 ReadU32(const RomFile *file, u32 offset)
{
    const u8 *p = file->data + offset;
    return p[0] | (p[1] << 8) | (p[2] << 16) | ((u32)p[3] << 24);
}

static u16 ReadU16(const RomFile *file, u32 offset)
{
    const u8 *p = file->data + offset;
    return (u16)(p[0] | (p[1] << 8));
}

static const RomFile *FileOfAddress(u32 address, int candidate, u32 *offsetOut)
{
    const RomFile *ovt;
    u32 entry;

    if (!sOverlayTable.loaded) {
        LoadFile(&sOverlayTable, PRCD_FILE_OVT);
    }
    ovt = &sOverlayTable;
    if (address >= 0x02000000 && sArm9.data != NULL && address < 0x02000000 + sArm9.size) {
        *offsetOut = address - 0x02000000;
        return candidate == 0 ? &sArm9 : NULL;
    }
    if (ovt->data == NULL) {
        return NULL;
    }
    for (entry = 0; entry + 32 <= ovt->size; entry += 32) {
        u32 id = ReadU32(ovt, entry);
        u32 ram = ReadU32(ovt, entry + 4);
        u32 size = ReadU32(ovt, entry + 8);
        u32 flags = ReadU32(ovt, entry + 28);
        const RomFile *file;
        if (address < ram || address >= ram + size || (flags & 0x01000000) != 0) {
            continue;
        }
        file = GetFile((int)id);
        if (file == NULL || file->data == NULL || address - ram >= file->size) {
            continue;
        }
        if (candidate-- == 0) {
            *offsetOut = address - ram;
            return file;
        }
    }
    return NULL;
}

static BOOL Matches(const RomFile *file, u32 offset, const u16 *pattern, int length)
{
    int i;
    if (file == NULL || file->data == NULL || offset + (u32)length > file->size) {
        return FALSE;
    }
    for (i = 0; i < length; i++) {
        if (pattern[i] != 0x100 && file->data[offset + i] != pattern[i]) {
            return FALSE;
        }
    }
    return TRUE;
}

#define ANY 0x100

typedef struct RomTable {
    const char *name;
    u8 *table;
    size_t size;
    int file;
    u32 hint;
    const char *group;
    s64 found;
} RomTable;

#define MAX_TABLES 64

static RomTable sTables[MAX_TABLES];
static int sTableCount;

void RomPatches_RegisterTable(const char *name, void *table, size_t size, int file, u32 hint, const char *group)
{
    if (sTableCount < MAX_TABLES) {
        sTables[sTableCount].name = name;
        sTables[sTableCount].table = (u8 *)table;
        sTables[sTableCount].size = size;
        sTables[sTableCount].file = file;
        sTables[sTableCount].hint = hint;
        sTables[sTableCount].group = group;
        sTables[sTableCount].found = -1;
        sTableCount++;
    }
}

static size_t SameBytes(const RomFile *file, u32 offset, const u8 *table, size_t size)
{
    size_t same = 0, i;
    for (i = 0; i < size; i++) {
        same += file->data[offset + i] == table[i];
    }
    return same;
}

static s64 SearchTable(const RomFile *file, const u8 *table, size_t size)
{
    enum { CHUNK = 12, SAMPLES = 24 };
    s64 candidates[SAMPLES * 4];
    int votes[SAMPLES * 4];
    int candidateCount = 0;
    int sample, best;

    if (size < 64 || file->size < size) {
        return -1;
    }
    for (sample = 0; sample < SAMPLES; sample++) {
        size_t chunk = (size - CHUNK) * (size_t)sample / (SAMPLES - 1);
        int hits = 0;
        u32 pos;
        for (pos = 0; pos + CHUNK <= file->size && hits < 4; pos++) {
            int i;
            if (file->data[pos] != table[chunk]
                || memcmp(file->data + pos, table + chunk, CHUNK) != 0) {
                continue;
            }
            hits++;
            {
                s64 start = (s64)pos - (s64)chunk;
                if (start < 0 || start + (s64)size > (s64)file->size) {
                    continue;
                }
                for (i = 0; i < candidateCount && candidates[i] != start; i++) {
                }
                if (i == candidateCount) {
                    if (candidateCount == (int)(sizeof(candidates) / sizeof(candidates[0]))) {
                        continue;
                    }
                    candidates[candidateCount] = start;
                    votes[candidateCount++] = 0;
                }
                votes[i]++;
            }
        }
    }
    best = -1;
    for (sample = 0; sample < candidateCount; sample++) {
        if (best < 0 || votes[sample] > votes[best]) {
            best = sample;
        }
    }
    return best >= 0 && votes[best] >= SAMPLES / 4 ? candidates[best] : -1;
}

static void ApplyTables(RomPatchesInfo *info)
{
    int i, j;

    for (i = 0; i < sTableCount; i++) {
        RomTable *t = &sTables[i];
        const RomFile *file = GetFile(t->file);
        if (file == NULL || file->data == NULL) {
            continue;
        }
        if (t->hint + t->size <= file->size
            && (t->group != NULL || SameBytes(file, t->hint, t->table, t->size) * 2 >= t->size)) {
            t->found = t->hint;
        } else if (t->group == NULL) {
            t->found = SearchTable(file, t->table, t->size);
        }
    }

    for (i = 0; i < sTableCount; i++) {
        RomTable *t = &sTables[i];
        size_t same, total;
        if (t->group == NULL || t->found < 0) {
            continue;
        }
        same = 0;
        total = 0;
        for (j = 0; j < sTableCount; j++) {
            RomTable *u = &sTables[j];
            if (u->group != NULL && strcmp(u->group, t->group) == 0 && u->found >= 0) {
                same += SameBytes(GetFile(u->file), (u32)u->found, u->table, u->size);
                total += u->size;
            }
        }
        if (same * 10 < total * 7) {
            printf("ROM patches: %s: the %s tables are not where expected, left as they are\n",
                   t->name, t->group);
            t->found = -1;
        }
    }

    for (i = 0; i < sTableCount; i++) {
        RomTable *t = &sTables[i];
        const RomFile *file;
        size_t differ;
        if (t->found < 0) {
            continue;
        }
        file = GetFile(t->file);
        differ = t->size - SameBytes(file, (u32)t->found, t->table, t->size);
        if (differ > 0) {
            memcpy(t->table, file->data + t->found, t->size);
            info->tablesChanged++;
            printf("ROM patches: %s from the ROM (%zu bytes differ)\n", t->name, differ);
        }
    }
}

#define TYPE_CHART_MAX 512

static u8 sTypeChart[TYPE_CHART_MAX][3];
static BOOL sHasTypeChart;

static BOOL LoadTypeChart(const RomFile *file, u32 offset)
{
    int rows = 0;
    while (rows < TYPE_CHART_MAX && offset + 3 <= file->size) {
        const u8 *row = file->data + offset;
        memcpy(sTypeChart[rows++], row, 3);
        offset += 3;
        if (row[0] == 0xFF) {
            return rows > 20;
        }
        if (row[0] != 0xFE && (row[0] >= 18 || row[1] >= 18
                               || (row[2] != 0 && row[2] != 5 && row[2] != 10 && row[2] != 20))) {
            return FALSE;
        }
    }
    return FALSE;
}

static void ApplyInstructions(RomPatchesInfo *info)
{
    const RomFile *arm9 = GetFile(ROM_FILE_ARM9);
    const RomFile *battle = GetFile(16);
    const RomFile *pokedex = GetFile(21);
    const RomFile *intro = GetFile(73);

    static const u16 shiny[] = { 0x58, 0x40, 0x12, 0x0C, 0x48, 0x40, 0x50, 0x40, ANY, 0x28, 0x01, 0xD2 };
    if (arm9->data != NULL && Matches(arm9, 0x75E48, shiny, (int)(sizeof(shiny) / sizeof(shiny[0])))) {
        info->shinyThreshold = arm9->data[0x75E50];
    }

    static const u16 obedience[] = { 0x0A, 0x98, 0xD7, 0xF5, 0xC4, 0xFE, ANY, 0x28, 0x02, 0xDB };
    if (battle != NULL && battle->data != NULL
        && Matches(battle, 0x1308A, obedience, (int)(sizeof(obedience) / sizeof(obedience[0])))) {
        info->obeyAllBadges = battle->data[0x13090];
    }

    static const u16 chartPool[] = {
        0x3C, 0x21, 0x00, 0x00, 0xCC, 0x2D, 0x00, 0x00, ANY, ANY, ANY, 0x02, 0xB0, 0x2D, 0x00, 0x00
    };
    if (battle != NULL && battle->data != NULL
        && Matches(battle, 0x1A184, chartPool, (int)(sizeof(chartPool) / sizeof(chartPool[0])))) {
        u32 address = ReadU32(battle, 0x1A18C);
        u32 offset;
        const RomFile *file;
        int candidate;
        for (candidate = 0; address != 0x0226ECD4 && !sHasTypeChart
             && (file = FileOfAddress(address, candidate, &offset)) != NULL; candidate++) {
            sHasTypeChart = LoadTypeChart(file, offset);
        }
        if (sHasTypeChart) {
            int i;
            for (i = 0; sTypeChart[i][0] != 0xFF; i++) {
                if (sTypeChart[i][0] != 0xFE && (sTypeChart[i][0] == 9 || sTypeChart[i][1] == 9)
                    && sTypeChart[i][2] != 10) {
                    info->extraType = TRUE;
                }
            }
            printf("ROM patches: the ROM's own type chart%s\n",
                   info->extraType ? ", with type 9 as a real type" : "");
        }
    }

    static const u16 pokedexSwitch[] = {
        0x11, 0x28, 0x38, 0xD8, 0x01, 0x18, 0x79, 0x44, 0x49, 0x88, 0x8F, 0x44
    };
    if (info->extraType && pokedex != NULL && pokedex->data != NULL
        && Matches(pokedex, 0xE400, pokedexSwitch, (int)(sizeof(pokedexSwitch) / sizeof(pokedexSwitch[0])))) {
        u32 tableOffset = 0xE40C;
        u32 target = 0xE40E + ReadU16(pokedex, tableOffset + 9 * 2);
        if (target + 2 <= pokedex->size && pokedex->data[target + 1] == 0x20) {
            info->extraTypePokedexIcon = pokedex->data[target];
        }
    }

    static const u16 introPool1[] = { 0x08, 0xB0, 0xF8, 0xBD, ANY, ANY, 0x00, 0x00, 0xD4, 0x39, 0x1D, 0x02 };
    static const u16 introPool2[] = { 0xF8, 0xBD, 0xC0, 0x46, ANY, ANY, 0x00, 0x00, 0x01, 0x4B, 0x02, 0x20 };
    if (intro != NULL && intro->data != NULL
        && Matches(intro, 0xF50, introPool1, (int)(sizeof(introPool1) / sizeof(introPool1[0])))
        && Matches(intro, 0x1584, introPool2, (int)(sizeof(introPool2) / sizeof(introPool2[0])))) {
        u16 species = ReadU16(intro, 0xF54);
        if (species == ReadU16(intro, 0x1588) && species > 0 && species <= NATIONAL_DEX_COUNT) {
            info->introSpecies = species;
        }
    }
}

static RomPatchesInfo sInfo = {
    .shinyThreshold = 8,
    .obeyAllBadges = 8,
    .extraTypePokedexIcon = 7,
    .introSpecies = SPECIES_BUNEARY,
};

void RomPatches_Apply(void)
{
    if (sInfo.applied) {
        return;
    }
    if (!LoadBundle() || GetFile(ROM_FILE_ARM9)->data == NULL) {
        printf("ROM patches: no rom_code in the pack, using built-in tables\n");
        sInfo.applied = TRUE;
        return;
    }
    sInfo.applied = TRUE;

    ApplyTables(&sInfo);
    ApplyInstructions(&sInfo);

    sInfo.modified = sInfo.tablesChanged > 0 || sInfo.shinyThreshold != 8 || sInfo.obeyAllBadges != 8
        || sHasTypeChart || sInfo.introSpecies != SPECIES_BUNEARY;
    sInfo.renegadePlatinum = sInfo.extraType;

    if (sInfo.modified) {
        printf("ROM patches: shiny below %d, obey from %d badges, intro %d%s\n",
               sInfo.shinyThreshold, sInfo.obeyAllBadges, sInfo.introSpecies,
               sInfo.renegadePlatinum ? " (Renegade Platinum)" : "");
    }

    free(sBundle);
    sBundle = NULL;
    sArm9.data = NULL;
    sOverlayTable.data = NULL;
    {
        int i;
        for (i = 0; i < MAX_OVERLAYS; i++) {
            sOverlays[i].data = NULL;
        }
    }
}

const RomPatchesInfo *RomPatches_Info(void)
{
    return &sInfo;
}

const u8 (*RomPatches_TypeChart(const u8 (*vanillaChart)[3]))[3]
{
    return sHasTypeChart ? (const u8(*)[3])sTypeChart : vanillaChart;
}
