#!/usr/bin/env python3
"""Decodes two FireRed/LeafGreen saves (128 KB .sav) and lists every byte that
differs between them, by struct field.

    python3 tests/save_diff.py before.sav after.sav

For each save it takes the newest complete save slot, as the game does
(src/save.c: 14 sectors, each with its id, checksum, signature and counter),
checks every sector's checksum and signature, and puts SaveBlock2, SaveBlock1
and PokemonStorage back together. It then compares them byte by byte, along
with the Hall of Fame and Trainer Tower sectors (28-31), and names each
changed run of bytes after its field (pokefirered include/global.h). Game
stats are also shown decrypted (they're XORed with SaveBlock2.encryptionKey).

Exits 1 if a save doesn't decode.
"""

import struct
import sys

SECTOR_SIZE = 0x1000
SECTOR_DATA_SIZE = 3968
SECTOR_SIGNATURE = 0x08012025
NUM_SECTORS_PER_SLOT = 14
EXTRA_SECTORS = range(28, 32)            # Hall of Fame 1-2, Trainer Tower 1-2

BLOCKS = [                               # name, size, sector ids
    ('SaveBlock2', 0xF24, [0]),
    ('SaveBlock1', 0x3D68, [1, 2, 3, 4]),
    ('PokemonStorage', 0x83D0, list(range(5, 14))),
]

# (offset, field) from include/global.h; a field runs to the next offset.
FIELDS = {
    'SaveBlock2': [
        (0x000, 'playerName'), (0x008, 'playerGender'), (0x009, 'specialSaveWarpFlags'),
        (0x00A, 'playerTrainerId'), (0x00E, 'playTimeHours'), (0x010, 'playTimeMinutes'),
        (0x011, 'playTimeSeconds'), (0x012, 'playTimeVBlanks'), (0x013, 'optionsButtonMode'),
        (0x014, 'options'), (0x018, 'pokedex'), (0x090, 'filler_90'), (0x098, 'localTimeOffset'),
        (0x0A0, 'lastBerryTreeUpdate'), (0x0A8, 'gcnLinkFlags'), (0x0AC, 'unkFlag1'),
        (0x0AD, 'unkFlag2'), (0x0AE, 'padding'), (0x0B0, 'battleTower'), (0x898, 'mapView'),
        (0xA98, 'linkBattleRecords'), (0xAF0, 'berryCrush'),
        (0xB00, 'pokeJump.jumpsInRow'), (0xB02, 'pokeJump.unused1'), (0xB04, 'pokeJump.excellentsInRow'),
        (0xB06, 'pokeJump.gamesWithMaxPlayers'), (0xB08, 'pokeJump.unused2'),
        (0xB0C, 'pokeJump.bestJumpScore'),
        (0xB10, 'berryPick.bestScore'), (0xB14, 'berryPick.berriesPicked'),
        (0xB16, 'berryPick.berriesPickedInRow'), (0xB18, 'berryPick.field_8..B'), (0xB1C, 'berryPick.padding'),
        (0xB20, 'filler_B20'), (0xF20, 'encryptionKey'),
    ],
    'SaveBlock1': [
        (0x0000, 'pos'), (0x0004, 'location'), (0x000C, 'continueGameWarp'), (0x0014, 'dynamicWarp'),
        (0x001C, 'lastHealLocation'), (0x0024, 'escapeWarp'), (0x002C, 'savedMusic'), (0x002E, 'weather'),
        (0x002F, 'weatherCycleStage'), (0x0030, 'flashLevel'), (0x0031, 'padding'), (0x0032, 'mapLayoutId'),
        (0x0034, 'playerPartyCount'), (0x0035, 'padding'), (0x0038, 'playerParty'), (0x0290, 'money'),
        (0x0294, 'coins'), (0x0296, 'registeredItem'), (0x0298, 'pcItems'), (0x0310, 'bagPocket_Items'),
        (0x03B8, 'bagPocket_KeyItems'), (0x0430, 'bagPocket_PokeBalls'), (0x0464, 'bagPocket_TMHM'),
        (0x054C, 'bagPocket_Berries'), (0x05F8, 'seen1'), (0x062C, 'berryBlenderRecords'),
        (0x0632, 'unused_632'), (0x0638, 'trainerRematchStepCounter'), (0x063A, 'trainerRematches'),
        (0x06A0, 'objectEvents'), (0x08E0, 'objectEventTemplates'), (0x0EE0, 'flags'), (0x1000, 'vars'),
        (0x1200, 'gameStats'), (0x1300, 'questLog'), (0x2CA0, 'easyChatProfile'),
        (0x2CAC, 'easyChatBattleStart'), (0x2CB8, 'easyChatBattleWon'), (0x2CC4, 'easyChatBattleLost'),
        (0x2CD0, 'mail'), (0x2F10, 'additionalPhrases'), (0x2F18, 'oldMan'), (0x2F54, 'dewfordTrends'),
        (0x2F80, 'daycare'), (0x309C, 'giftRibbons'), (0x30A7, 'externalEventData'),
        (0x30BB, 'externalEventFlags'), (0x30D0, 'roamer'), (0x30EC, 'enigmaBerry'),
        (0x3120, 'mysteryGift.newsCrc'), (0x3124, 'mysteryGift.news'), (0x32E0, 'mysteryGift.cardCrc'),
        (0x32E4, 'mysteryGift.card'), (0x3430, 'mysteryGift.cardMetadataCrc'),
        (0x3434, 'mysteryGift.cardMetadata'), (0x3458, 'mysteryGift.questionnaireWords'),
        (0x3460, 'mysteryGift.newsMetadata'), (0x3464, 'mysteryGift.trainerIds'),
        (0x348C, 'unused_348C'), (0x361C, 'ramScript.checksum'), (0x3620, 'ramScript.data'),
        (0x3A08, 'recordMixingGift'), (0x3A18, 'seen2'), (0x3A4C, 'rivalName'), (0x3A54, 'fameChecker'),
        (0x3A94, 'unused_3A94'), (0x3AD4, 'registeredTexts'), (0x3BA8, 'trainerNameRecords'),
        (0x3C98, 'route5DayCareMon'), (0x3D24, 'unused_3D24'), (0x3D34, 'towerChallengeId'),
        (0x3D38, 'trainerTower'),
    ],
    'PokemonStorage': [(0x0000, 'currentBox'), (0x0001, 'padding'), (0x0004, 'boxes'),
                       (0x8344, 'boxNames'), (0x83C2, 'boxWallpapers')],
}

SB1_FLAGS, SB1_VARS, SB1_GAME_STATS, SB1_QUEST_LOG = 0x0EE0, 0x1000, 0x1200, 0x1300
SB1_OBJECT_EVENTS = 0x06A0
OBJECT_EVENT_BYTES = 0x24      # struct ObjectEvent; 16 of them up to 0x08E0
QUEST_LOG_SCENE_BYTES = (0x2CA0 - 0x1300) // 4
BOX_MON_BYTES = 80
IN_BOX_COUNT = 30
SB2_ENCRYPTION_KEY = 0xF20
NUM_GAME_STATS = 64
GAME_STAT_NAMES = {0: 'SAVED_GAME', 5: 'STEPS', 15: 'USED_POKECENTER', 38: 'SHOPPED',
                   51: 'BERRY_CRUSH_POINTS'}


class SaveError(Exception):
    pass


def checksum(data):
    """CalculateChecksum (src/save.c)."""
    total = sum(struct.unpack(f'<{len(data) // 4}I', data)) & 0xFFFFFFFF
    return ((total >> 16) + total) & 0xFFFF


def read_slot(save, slot):
    """The slot's sectors by id, or None if any is missing or bad."""
    sectors = {}
    counter = None
    for i in range(NUM_SECTORS_PER_SLOT):
        at = (slot * NUM_SECTORS_PER_SLOT + i) * SECTOR_SIZE
        sector_id, sum16, signature, sector_counter = struct.unpack_from('<HHII', save, at + 0xFF4)
        if signature != SECTOR_SIGNATURE or sector_id >= NUM_SECTORS_PER_SLOT or sector_id in sectors:
            return None
        sectors[sector_id] = (at, sum16)
        counter = sector_counter if counter is None else counter
        if sector_counter != counter:
            return None
    for name, size, ids in BLOCKS:
        for n, sector_id in enumerate(ids):
            at, sum16 = sectors[sector_id]
            length = min(size - n * SECTOR_DATA_SIZE, SECTOR_DATA_SIZE)
            if checksum(save[at:at + length]) != sum16:
                raise SaveError(f'slot {slot + 1}: sector id {sector_id} ({name}) has a bad checksum')
    return counter, sectors


def decode(save):
    """{'SaveBlock2': bytes, ..., 'extra': bytes, 'counter': n, 'slot': n} from the newest slot."""
    if len(save) != 0x20000:
        raise SaveError(f'{len(save)} bytes, not 128 KB')
    slots = [(read_slot(save, slot), slot) for slot in (0, 1)]
    slots = [(found, slot) for found, slot in slots if found]
    if not slots:
        raise SaveError('no complete save slot')
    (counter, sectors), slot = max(slots, key=lambda s: s[0][0])
    out = {'counter': counter, 'slot': slot + 1}
    for name, size, ids in BLOCKS:
        data = b''.join(save[sectors[i][0]:sectors[i][0] + SECTOR_DATA_SIZE] for i in ids)
        out[name] = data[:size]
    out['extra'] = b''.join(save[s * SECTOR_SIZE:(s + 1) * SECTOR_SIZE] for s in EXTRA_SECTORS)
    return out


def field_name(block, offset, with_offset=True):
    """The field at `offset`, as `field` or `field+0x<offset in it>` (with_offset),
    with the flag, var, game stat, quest log scene, object or box slot it is in."""
    if block == 'extra':
        return f'sector {EXTRA_SECTORS[0] + offset // SECTOR_SIZE} (Hall of Fame / Trainer Tower)'
    fields = FIELDS[block]
    name, start = fields[0][1], fields[0][0]
    for at, field in fields:
        if at > offset:
            break
        name, start = field, at
    detail = ''
    if block == 'SaveBlock1' and name == 'objectEvents':
        index, start = divmod(offset - SB1_OBJECT_EVENTS, OBJECT_EVENT_BYTES)
        name, start = f'objectEvents[{index}]', offset - start
    elif block == 'SaveBlock1' and name == 'flags':
        bit = (offset - SB1_FLAGS) * 8
        detail = f' (flags 0x{bit:X}-0x{bit + 7:X})'
    elif block == 'SaveBlock1' and name == 'vars':
        detail = f' (var 0x{0x4000 + (offset - SB1_VARS) // 2:X})'
    elif block == 'SaveBlock1' and name == 'gameStats':
        stat = (offset - SB1_GAME_STATS) // 4
        detail = f' (game stat {stat} {GAME_STAT_NAMES.get(stat, "")})'.replace(' )', ')')
    elif block == 'SaveBlock1' and name == 'questLog':
        detail = f' (scene {(offset - SB1_QUEST_LOG) // QUEST_LOG_SCENE_BYTES})'
    elif block == 'PokemonStorage' and name == 'boxes':
        mon = (offset - 4) // BOX_MON_BYTES
        detail = f' (box {mon // IN_BOX_COUNT + 1}, slot {mon % IN_BOX_COUNT + 1})'
    if detail or not with_offset or offset == start:
        return f'{name}{detail}'
    return f'{name}+0x{offset - start:X}'


def changed_runs(a, b):
    """[(start, end)] runs of differing bytes, joining runs up to 3 bytes apart."""
    runs = []
    i = 0
    while i < len(a):
        if a[i] == b[i]:
            i += 1
            continue
        start = end = i
        j = i
        while j < len(a) and j - end <= 3:
            if a[j] != b[j]:
                end = j
            j += 1
        runs.append((start, end + 1))
        i = end + 1
    return runs


def game_stats(sb1, sb2):
    key = struct.unpack_from('<I', sb2, SB2_ENCRYPTION_KEY)[0]
    return [struct.unpack_from('<I', sb1, SB1_GAME_STATS + 4 * i)[0] ^ key for i in range(NUM_GAME_STATS)]


def diff(before, after):
    """[(block, offset, length, field, old bytes, new bytes)] for every changed run."""
    out = []
    for block in ('SaveBlock2', 'SaveBlock1', 'PokemonStorage', 'extra'):
        a, b = before[block], after[block]
        for start, end in changed_runs(a, b):
            # A run that crosses fields is split at field boundaries; it is named
            # after its first byte.
            at = start
            while at < end:
                field = field_name(block, at, with_offset=False)
                stop = at + 1
                while stop < end and field_name(block, stop, with_offset=False) == field:
                    stop += 1
                out.append((block, at, stop - at, field_name(block, at), a[at:stop], b[at:stop]))
                at = stop
    return out


def main():
    paths = sys.argv[1:3]
    try:
        before, after = (decode(open(p, 'rb').read()) for p in paths)
    except SaveError as error:
        print(f'bad save: {error}')
        return 1
    for path, save in zip(paths, (before, after)):
        print(f'{path}: slot {save["slot"]}, save counter {save["counter"]}, all checksums good')
    changes = diff(before, after)
    for block, at, length, name, old, new in changes:
        print(f'{block}+0x{at:04X} [{length}] {name}: {old.hex()} -> {new.hex()}')
    stats = list(zip(game_stats(before['SaveBlock1'], before['SaveBlock2']),
                     game_stats(after['SaveBlock1'], after['SaveBlock2'])))
    for i, (old, new) in enumerate(stats):
        if old != new:
            print(f'  game stat {i} {GAME_STAT_NAMES.get(i, "")}: {old} -> {new} (decrypted)')
    print(f'{len(changes)} changed field(s)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
