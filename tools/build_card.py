#!/usr/bin/env python3
"""Builds the Joyful Game Corner star Wonder Card for the Nintendo Switch's
FireRed and LeafGreen (English, ROM revision 10).

    python3 tools/build_card.py            # writes wc3/Joyful Game Corner Star.wc3

Needs the arm-none-eabi binutils (as, ld, objcopy, nm) on PATH.

The card's RAM script, run by the deliveryman upstairs in any Pokemon Center:

  1. checks the ROM header (BPRE or BPGE, English, revision 10) and stops on
     any other game,
  2. asks before doing anything,
  3. loads trampoline.s into the script context's data registers and runs
     set_records.s, which sits in the script itself, through it,
  4. tells the player to save.

The addresses come from pret/pokefirered's `make firered_switch
leafgreen_switch`, which builds both Switch ROMs byte for byte (see
tools/symbols.sh). They are the same in both games.
"""

import os
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CARD_DIR = os.path.join(ROOT, 'card')
OUT_DIR = os.path.join(ROOT, 'wc3')
OUT_NAME = 'Joyful Game Corner Star.wc3'

# ---- the Switch ROMs (BPRE/BPGE revision 10), from pret/pokefirered
SCRIPT_CONTEXT = 0x03000FB0      # sGlobalScriptContext
SB2_PTR = 0x030042DC             # gSaveBlock2Ptr
SAVE_BLOCK_1 = 0x02025528        # gSaveBlock1, the base SaveBlock1 moves from

# struct ScriptContext: scriptPtr at 8, data[4] at 0x64.
SCRIPT_PTR = SCRIPT_CONTEXT + 0x08
CONTEXT_DATA = SCRIPT_CONTEXT + 0x64

# SaveBlock1.ramScript.data.script: the RAM script's place in SaveBlock1.
RAM_SCRIPT_IN_SB1 = 0x3624
RAM_SCRIPT_BYTES = 995

# The ROM header bytes the script checks.
ROM_GAME_CODE = 0x080000AC       # 'BPRE' / 'BPGE'
ROM_REVISION = 0x080000BC
REVISION_SWITCH = 10

# ---- Wonder Card
WONDER_CARD_BYTES = 332
CARD_TEXT_AT = 10
CARD_TEXT_BYTES = 40
FLAG_ID = 1200                   # nonzero; outside 1000..1019, so tied to no "received" flag
ID_NUMBER = 1200
ICON_SPECIES = 85                # SPECIES_DODRIO
BG_TYPE = 4                      # 0..7
CARD_TYPE_GIFT = 0
SEND_TYPE_DISALLOWED = 0

CARD = {
    'title': 'GAME CORNER STAR',
    'subtitle': 'Minigame records',
    'body': [
        'Sets the records of POKéMON',
        'JUMP and DODRIO BERRY PICKING',
        'to 200 for the TRAINER CARD',
        'star. See the 2F deliveryman.',
    ],
    'footer': ['FireRed/LeafGreen on Switch', ''],
}

TEXTS = {
    'ask': 'This card sets your POKéMON JUMP\n'
           'and DODRIO BERRY PICKING records\\p'
           'to 200 jumps and 200 BERRIES,\n'
           'with best scores of 4,000 and\\p'
           '6,000. Records that are higher\n'
           'already stay as they are.\\p'
           'Shall I set them now?',
    'done': 'Done! Your records are set.\\p'
            'Save the game to keep them, then\n'
            'look at your TRAINER CARD.\\p'
            'The records are on the signs in\n'
            'TWO ISLAND’s JOYFUL GAME CORNER.',
    'declined': 'Come back any time.',
    'wrong_rom': 'This gift only works with the\n'
                 'Switch’s FireRed and LeafGreen.',
}

# ---- Gen 3 text (charmap.txt)
CHARSET = {' ': 0x00, 'é': 0x1B, '&': 0x2D, '!': 0xAB, '?': 0xAC, '.': 0xAD, '-': 0xAE,
           '’': 0xB4, "'": 0xB4, ',': 0xB8, '/': 0xBA, ':': 0xF0,
           '\\l': 0xFA, '\\p': 0xFB, '\n': 0xFE}
CHARSET.update({chr(ord('0') + i): 0xA1 + i for i in range(10)})
CHARSET.update({chr(ord('A') + i): 0xBB + i for i in range(26)})
CHARSET.update({chr(ord('a') + i): 0xD5 + i for i in range(26)})
EOS = 0xFF


def encode_text(text, terminate=True):
    out = []
    i = 0
    while i < len(text):
        two = text[i:i + 2]
        if two in ('\\l', '\\p'):
            out.append(CHARSET[two])
            i += 2
            continue
        if text[i] not in CHARSET:
            raise ValueError(f'no game character for {text[i]!r} in {text!r}')
        out.append(CHARSET[text[i]])
        i += 1
    return out + ([EOS] if terminate else [])


# ---- script commands (pokefirered data/script_cmd_table.inc)
LT, EQ, GT, LE, GE, NE = range(6)
VAR_RESULT = 0x800D
VIRTUAL_BASE = 0x08000000


def u16(v):
    return list(struct.pack('<H', v))


def u32(v):
    return list(struct.pack('<I', v))


def nop():
    return [0x00]


def end():
    return [0x02]


def loadword(index, value):
    return [0x0F, index] + u32(value)


def compare_ptr_to_value(addr, value):
    return [0x1F] + u32(addr) + [value]


def compare_var_to_value(var, value):
    return [0x21] + u16(var) + u16(value)


def callnative(addr):
    return [0x23] + u32(addr)


def playfanfare(song):
    return [0x31] + u16(song)


def waitfanfare():
    return [0x32]


def faceplayer():
    return [0x5A]


def waitmessage():
    return [0x66]


def closemessage():
    return [0x68]


def lock():
    return [0x6A]


def release():
    return [0x6C]


def waitbuttonpress():
    return [0x6D]


def yesnobox(left=20, top=8):
    return [0x6E, left, top]


def setvaddress(addr):
    return [0xB8] + u32(addr)


# vgoto/vgoto_if/vmessage take addresses relative to setvaddress; a
# ('label', name) item stands for a label's 4-byte address.
def vgoto_if(cond, label):
    return [0xBB, cond, ('label', label)]


def vmessage(label):
    return [0xBD, ('label', label)]


def define(name):
    return [('define', name)]


def align4_before(n_after):
    """Pads with nops so that the item n_after bytes after this point lands
    on a 4-byte boundary."""
    return [('align', n_after)]


def say(text):
    return vmessage(f'text_{text}') + waitmessage() + waitbuttonpress() + closemessage() + release() + end()


MUS_LEVEL_UP = 257


def layout(items):
    """Resolves labels and alignment; returns the script bytes and the labels'
    offsets."""
    def size(item, at):
        if isinstance(item, tuple):
            kind = item[0]
            if kind == 'label':
                return 4
            if kind == 'define':
                return 0
            if kind == 'align':
                return -(at + item[1]) & 3
        return 1

    labels = {}
    at = 0
    for item in items:
        if isinstance(item, tuple) and item[0] == 'define':
            if item[1] in labels:
                raise ValueError(f'label {item[1]} defined twice')
            labels[item[1]] = at
        at += size(item, at)

    out = []
    for item in items:
        if isinstance(item, tuple):
            kind = item[0]
            if kind == 'label':
                out += u32(VIRTUAL_BASE + labels[item[1]])
            elif kind == 'align':
                out += nop() * size(item, len(out))
        else:
            out.append(item)
    return bytes(out), labels


# ---- native code
def assemble(source, symbols, workdir):
    obj = os.path.join(workdir, 'out.o')
    elf = os.path.join(workdir, 'out.elf')
    binary = os.path.join(workdir, 'out.bin')
    defsyms = []
    for key, value in symbols.items():
        defsyms += ['--defsym', f'{key}={value}']
    subprocess.run(['arm-none-eabi-as', '-mcpu=arm7tdmi', '-mthumb', *defsyms, '-o', obj,
                    os.path.join(CARD_DIR, source)], check=True)
    subprocess.run(['arm-none-eabi-ld', '-Ttext=0', '-o', elf, obj], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(['arm-none-eabi-objcopy', '-O', 'binary', elf, binary], check=True)
    with open(binary, 'rb') as f:
        code = f.read()
    labels = {}
    nm = subprocess.run(['arm-none-eabi-nm', elf], check=True, capture_output=True, text=True).stdout
    for line in nm.splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[1] in 'tT':
            labels[parts[2]] = int(parts[0], 16)
    return code, labels


def build_script():
    with tempfile.TemporaryDirectory() as workdir:
        trampoline, _ = assemble('trampoline.s', {'SCRIPT_PTR': SCRIPT_PTR}, workdir)
        routine, labels = assemble('set_records.s', {'SCRIPT_PTR': SCRIPT_PTR, 'SB2_PTR': SB2_PTR}, workdir)
    if len(trampoline) != 16:
        raise ValueError(f'the trampoline is {len(trampoline)} bytes, not 16')
    if labels.get('resume') != len(routine):
        raise ValueError('set_records.s must end at its `resume` label')

    load_trampoline = []
    for i in range(4):
        load_trampoline += loadword(i, struct.unpack_from('<I', trampoline, 4 * i)[0])

    items = (
        setvaddress(VIRTUAL_BASE)       # must be the first command: labels count from here
        + lock() + faceplayer()
        # BPRE or BPGE, English, revision 10
        + compare_ptr_to_value(ROM_GAME_CODE + 0, ord('B')) + vgoto_if(NE, 'wrong_rom')
        + compare_ptr_to_value(ROM_GAME_CODE + 1, ord('P')) + vgoto_if(NE, 'wrong_rom')
        + compare_ptr_to_value(ROM_GAME_CODE + 2, ord('R')) + vgoto_if(EQ, 'game_ok')
        + compare_ptr_to_value(ROM_GAME_CODE + 2, ord('G')) + vgoto_if(NE, 'wrong_rom')
        + define('game_ok')
        + compare_ptr_to_value(ROM_GAME_CODE + 3, ord('E')) + vgoto_if(NE, 'wrong_rom')
        + compare_ptr_to_value(ROM_REVISION, REVISION_SWITCH) + vgoto_if(NE, 'wrong_rom')

        + vmessage('text_ask') + waitmessage() + yesnobox()
        + compare_var_to_value(VAR_RESULT, 0) + vgoto_if(EQ, 'declined')
        + closemessage()

        + load_trampoline
        # set_records must start 4-byte aligned, right after the callnative
        + align4_before(5)
        + callnative(CONTEXT_DATA | 1)
        + define('set_records') + list(routine)

        + playfanfare(MUS_LEVEL_UP) + waitfanfare()
        + say('done')
        + define('declined') + say('declined')
        + define('wrong_rom') + say('wrong_rom')
    )
    for name, text in TEXTS.items():
        items += define(f"text_{name}") + encode_text(text)

    script, script_labels = layout(items)
    if script_labels['set_records'] % 4:
        raise ValueError('set_records is not 4-byte aligned')
    if len(script) > RAM_SCRIPT_BYTES:
        raise ValueError(f'the script is {len(script)} bytes, over {RAM_SCRIPT_BYTES}')
    return script, script_labels


def card_text(text):
    data = encode_text(text, terminate=False)
    if len(data) > CARD_TEXT_BYTES:
        raise ValueError(f'card text too long: {text!r}')
    return bytes(data) + b'\xff' * (CARD_TEXT_BYTES - len(data))


def build_wonder_card():
    card = bytearray(struct.pack('<HHI', FLAG_ID, ICON_SPECIES, ID_NUMBER))
    card.append(CARD_TYPE_GIFT | (BG_TYPE << 2) | (SEND_TYPE_DISALLOWED << 6))
    card.append(0)                   # maxStamps
    for text in [CARD['title'], CARD['subtitle'], *CARD['body'], *CARD['footer']]:
        card += card_text(text)
    card += b'\x00\x00'              # struct padding
    assert len(card) == WONDER_CARD_BYTES
    return bytes(card)


# ---- .wc3 (PKHeX WC3 plugin / Mystery Gift Tool), international layout:
#   0x000 u32 card CRC, 0x004 WonderCard (332), 0x150 u32 metadata CRC,
#   0x154 WonderCardMetadata (36), ..., 0x1A0 u32 RAM script CRC,
#   0x1A4 RamScriptData (magic, map group, map num, object id, script[995], pad).
WC3_BYTES = 0x58C
WC3_CARD = 0x004
WC3_METADATA_CRC = 0x150
WC3_METADATA = 0x154
WC3_METADATA_BYTES = 36
WC3_METADATA_ICON = 6
WC3_RAM_SCRIPT = 0x1A0
RAM_SCRIPT_DATA_BYTES = 1000     # sizeof(struct RamScriptData), padded by agbcc
RAM_SCRIPT_MAGIC = 51
NO_MAP = 0xFF


def _crc16_table():
    # gCrc16Table (src/util.c): the reflected CCITT polynomial 0x8408
    table = []
    for i in range(256):
        crc = i
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8408 if crc & 1 else crc >> 1
        table.append(crc)
    return table


CRC16_TABLE = _crc16_table()


def crc16(data):
    """CalcCRC16WithTable (src/util.c)."""
    crc = 0x1121
    for byte in data:
        crc = (crc >> 8) ^ CRC16_TABLE[(crc ^ byte) & 0xFF]
    return ~crc & 0xFFFF


def build_wc3(card, script):
    wc3 = bytearray(WC3_BYTES)
    wc3[WC3_CARD:WC3_CARD + len(card)] = card
    struct.pack_into('<I', wc3, 0, crc16(card))

    metadata = bytearray(WC3_METADATA_BYTES)
    metadata[WC3_METADATA_ICON:WC3_METADATA_ICON + 2] = card[2:4]
    wc3[WC3_METADATA:WC3_METADATA + WC3_METADATA_BYTES] = metadata
    struct.pack_into('<I', wc3, WC3_METADATA_CRC, crc16(metadata))

    data = bytearray(RAM_SCRIPT_DATA_BYTES)
    data[0:4] = bytes([RAM_SCRIPT_MAGIC, NO_MAP, NO_MAP, NO_MAP])
    data[4:4 + len(script)] = script
    wc3[WC3_RAM_SCRIPT + 4:WC3_RAM_SCRIPT + 4 + RAM_SCRIPT_DATA_BYTES] = data
    struct.pack_into('<I', wc3, WC3_RAM_SCRIPT, crc16(data))
    return bytes(wc3)


def main():
    assert SAVE_BLOCK_1 % 4 == 0 and RAM_SCRIPT_IN_SB1 % 4 == 0, 'the RAM script must be 4-byte aligned'
    script, labels = build_script()
    card = build_wonder_card()
    wc3 = build_wc3(card, script)
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, OUT_NAME)
    with open(path, 'wb') as f:
        f.write(wc3)
    print(f'{path}: script {len(script)} of {RAM_SCRIPT_BYTES} bytes, '
          f'set_records at +0x{labels["set_records"]:x}')


if __name__ == '__main__':
    sys.exit(main())
