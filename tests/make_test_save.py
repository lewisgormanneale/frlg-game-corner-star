#!/usr/bin/env python3
"""Makes a bare FireRed/LeafGreen save for testing the card in an emulator:
a player called TEST standing below the Mystery Gift deliveryman upstairs in
Viridian City's Pokemon Center, with a .wc3's Wonder Card and RAM script in
the save, as Mystery Gift (or PKHeX) would leave them.

    python3 tests/make_test_save.py <card.wc3> <out.sav> [jumps] [berries] [--mystery-gift]

Everything else is zero: no party, no items, no flags. The game is told to
load the map fresh on Continue (the continue-game warp), so the saved map view
isn't needed. Layouts are pokefirered's include/global.h and src/save.c.
"""

import os
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools'))
import build_card as bc  # noqa: E402

SECTOR_DATA_SIZE = 3968
SECTOR_SIZE = 0x1000
SECTOR_SIGNATURE = 0x08012025
NUM_SECTORS_PER_SLOT = 14
SAVE_BYTES = 0x20000             # Flash 1M

SAVE_BLOCK_2_BYTES = 0xF24
SAVE_BLOCK_1_BYTES = 0x3D68
POKEMON_STORAGE_BYTES = 0x83D0

# SaveBlock2
SB2_PLAYER_NAME = 0x000
SB2_SPECIAL_SAVE_WARP_FLAGS = 0x009
SB2_TRAINER_ID = 0x00A
SB2_OPTIONS = 0x014
OPTIONS_TEXT_SPEED_FAST = 2
SB2_POKE_JUMP_JUMPS_IN_ROW = 0xB00
SB2_BERRY_PICK_BERRIES_PICKED = 0xB14
SB2_POKE_JUMP_BEST_JUMP_SCORE = 0xB0C
SB2_BERRY_PICK_BEST_SCORE = 0xB10
CONTINUE_GAME_WARP = 1

# SaveBlock1
SB1_FLAGS = 0x0EE0
FLAG_SYS_MYSTERY_GIFT_ENABLED = 0x839  # MYSTERY GIFT on the main menu
SB1_CONTINUE_GAME_WARP = 0x000C  # struct WarpData: mapGroup, mapNum, warpId, x, y
SB1_CARD_CRC = 0x32E0            # mysteryGift (0x3120) + newsCrc + WonderNews (444)
SB1_CARD = 0x32E4
SB1_CARD_METADATA_CRC = 0x3430
SB1_CARD_METADATA = 0x3434
SB1_RAM_SCRIPT = 0x361C          # u32 checksum, then RamScriptData

# MAP_VIRIDIAN_CITY_POKEMON_CENTER_2F, the tile below the deliveryman (1, 2)
MAP_GROUP, MAP_NUM = 5, 5
PLAYER_X, PLAYER_Y = 1, 3


def checksum(data):
    """CalculateChecksum (src/save.c)."""
    total = sum(struct.unpack(f'<{len(data) // 4}I', data)) & 0xFFFFFFFF
    return ((total >> 16) + total) & 0xFFFF


def make_save(wc3, jumps=0, berries=0, mystery_gift=False, jump_score=0, berry_score=0):
    sb2 = bytearray(SAVE_BLOCK_2_BYTES)
    sb2[SB2_PLAYER_NAME:SB2_PLAYER_NAME + 5] = bytes(bc.encode_text('TEST'))
    sb2[SB2_SPECIAL_SAVE_WARP_FLAGS] = CONTINUE_GAME_WARP
    sb2[SB2_TRAINER_ID:SB2_TRAINER_ID + 4] = struct.pack('<HH', 12345, 54321)
    sb2[SB2_OPTIONS] = OPTIONS_TEXT_SPEED_FAST
    struct.pack_into('<H', sb2, SB2_POKE_JUMP_JUMPS_IN_ROW, jumps)
    struct.pack_into('<H', sb2, SB2_BERRY_PICK_BERRIES_PICKED, berries)
    struct.pack_into('<I', sb2, SB2_POKE_JUMP_BEST_JUMP_SCORE, jump_score)
    struct.pack_into('<I', sb2, SB2_BERRY_PICK_BEST_SCORE, berry_score)

    sb1 = bytearray(SAVE_BLOCK_1_BYTES)
    if mystery_gift:
        sb1[SB1_FLAGS + FLAG_SYS_MYSTERY_GIFT_ENABLED // 8] |= 1 << (FLAG_SYS_MYSTERY_GIFT_ENABLED % 8)
    struct.pack_into('<bbbxhh', sb1, SB1_CONTINUE_GAME_WARP, MAP_GROUP, MAP_NUM, -1, PLAYER_X, PLAYER_Y)
    # A .wc3 keeps the save's own layout from the card's CRC to the metadata's end, and the
    # RAM script (checksum and data) at 0x1A0.
    sb1[SB1_CARD_CRC:SB1_CARD_METADATA + 36] = wc3[0:0x154 + 36]
    sb1[SB1_RAM_SCRIPT:SB1_RAM_SCRIPT + 4 + bc.RAM_SCRIPT_DATA_BYTES] = \
        wc3[bc.WC3_RAM_SCRIPT:bc.WC3_RAM_SCRIPT + 4 + bc.RAM_SCRIPT_DATA_BYTES]

    storage = bytearray(POKEMON_STORAGE_BYTES)
    chunks = [sb2] + [sb1[i:i + SECTOR_DATA_SIZE] for i in range(0, len(sb1), SECTOR_DATA_SIZE)] \
        + [storage[i:i + SECTOR_DATA_SIZE] for i in range(0, len(storage), SECTOR_DATA_SIZE)]
    assert len(chunks) == NUM_SECTORS_PER_SLOT

    save = bytearray(b'\xff' * SAVE_BYTES)
    for slot, counter in ((0, 2), (1, 1)):
        for sector_id, chunk in enumerate(chunks):
            sector = bytearray(SECTOR_SIZE)
            sector[:len(chunk)] = chunk
            struct.pack_into('<HHII', sector, 0xFF4, sector_id, checksum(bytes(chunk)),
                             SECTOR_SIGNATURE, counter)
            at = (slot * NUM_SECTORS_PER_SLOT + sector_id) * SECTOR_SIZE
            save[at:at + SECTOR_SIZE] = sector
    return bytes(save)


def read_records(save):
    """The Pokemon Jump and Dodrio Berry Picking records in the newest save slot."""
    best = None
    for slot in range(2):
        for i in range(NUM_SECTORS_PER_SLOT):
            at = (slot * NUM_SECTORS_PER_SLOT + i) * SECTOR_SIZE
            sector_id, _, signature, counter = struct.unpack_from('<HHII', save, at + 0xFF4)
            if signature == SECTOR_SIGNATURE and sector_id == 0 and (best is None or counter > best[0]):
                best = (counter, at)
    _, at = best
    return (struct.unpack_from('<H', save, at + SB2_POKE_JUMP_JUMPS_IN_ROW)[0],
            struct.unpack_from('<H', save, at + SB2_BERRY_PICK_BERRIES_PICKED)[0])


def main():
    mystery_gift = '--mystery-gift' in sys.argv
    args = [arg for arg in sys.argv[1:] if arg != '--mystery-gift']
    wc3_path, out_path = args[:2]
    jumps = int(args[2]) if len(args) > 2 else 0
    berries = int(args[3]) if len(args) > 3 else 0
    with open(wc3_path, 'rb') as f:
        wc3 = f.read()
    with open(out_path, 'wb') as f:
        f.write(make_save(wc3, jumps, berries, mystery_gift))


if __name__ == '__main__':
    main()
