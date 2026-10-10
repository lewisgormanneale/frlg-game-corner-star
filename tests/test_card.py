#!/usr/bin/env python3
"""Tests for the Joyful Game Corner star card, without the game.

Runs the card's RAM script on a small model of the game's script engine
(the commands the card uses, as pokefirered's src/scrcmd.c does them), with
the script in SaveBlock1 at every place the game can move it to, and runs the
card's Thumb code on an ARM CPU (Unicorn) against the Switch ROMs' addresses.

    pip install unicorn
    python3 tests/test_card.py

Needs the arm-none-eabi binutils, like the builder.
"""

import os
import struct
import sys
import unittest

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6,
                               UC_ARM_REG_R7, UC_ARM_REG_SP)

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools'))
import build_card as bc  # noqa: E402

EWRAM = 0x02000000
IWRAM = 0x03000000
ROM = 0x08000000
SAVE_BLOCK_2 = 0x02024584          # gSaveBlock2 (Switch ROMs)
SAVEBLOCK_MOVE_RANGE = 128         # SetSaveBlocksPointers: Random() & 0x7C
RETURN_TO = 0x03007F00             # where the native code returns to
STACK = 0x03007E00

# The records the card raises: offset in SaveBlock2, size, and what it raises them to.
RECORDS = {
    'jumps': (0xB00, 2, 200),           # pokeJump.jumpsInRow
    'jump_score': (0xB0C, 4, 4000),     # pokeJump.bestJumpScore
    'berry_score': (0xB10, 4, 6000),    # berryPick.bestScore
    'berries': (0xB14, 2, 200),         # berryPick.berriesPicked
}
TARGETS = {name: target for name, (_, _, target) in RECORDS.items()}

# ScriptMenu_YesNo leaves 1 for YES and 0 for NO in VAR_RESULT.
YES, NO = 1, 0

# sScriptConditionTable[condition][comparisonResult] (src/scrcmd.c)
CONDITIONS = [
    [1, 0, 0],  # LT
    [0, 1, 0],  # EQ
    [0, 0, 1],  # GT
    [1, 1, 0],  # LE
    [0, 1, 1],  # GE
    [1, 0, 1],  # NE
]


def compare(a, b):
    return 0 if a < b else 1 if a == b else 2


class Game:
    """Memory and a script engine, enough for the card's script."""

    def __init__(self, header=b'BPRE', revision=10, sb_offset=0, **records):
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.uc.mem_map(EWRAM, 0x40000)
        self.uc.mem_map(IWRAM, 0x8000)
        self.uc.mem_map(ROM, 0x1000)
        self.uc.mem_write(ROM + 0xAC, header)
        self.uc.mem_write(ROM + 0xBC, bytes([revision]))
        self.sb1 = bc.SAVE_BLOCK_1 + sb_offset
        self.sb2 = SAVE_BLOCK_2 + sb_offset
        self.write32(bc.SB2_PTR, self.sb2)
        # Fill the rest of pokeJump/berryPick so stray writes show.
        for at in range(self.sb2 + 0xB00, self.sb2 + 0xB20):
            self.uc.mem_write(at, b'\x5a')
        for name, (offset, size, _) in RECORDS.items():
            self.uc.mem_write(self.sb2 + offset, records.get(name, 0).to_bytes(size, 'little'))
        self.before = bytes(self.uc.mem_read(EWRAM, 0x40000))
        self.vars = {}
        self.messages = []
        self.fanfares = []
        self.locked = False

    def records(self):
        return {name: int.from_bytes(self.read(self.sb2 + offset, size), 'little')
                for name, (offset, size, _) in RECORDS.items()}

    def record_bytes(self):
        """The EWRAM addresses of the four records."""
        return {self.sb2 + offset + i for offset, size, _ in RECORDS.values() for i in range(size)}

    def read(self, at, n):
        return bytes(self.uc.mem_read(at, n))

    def read16(self, at):
        return struct.unpack('<H', self.read(at, 2))[0]

    def read32(self, at):
        return struct.unpack('<I', self.read(at, 4))[0]

    def write16(self, at, v):
        self.uc.mem_write(at, struct.pack('<H', v))

    def write32(self, at, v):
        self.uc.mem_write(at, struct.pack('<I', v))

    def text(self, at):
        out = bytearray()
        while self.read(at, 1)[0] != bc.EOS:
            out += self.read(at, 1)
            at += 1
            assert len(out) < 400, 'unterminated text'
        return bytes(out)

    def install(self, wc3):
        """Puts the RAM script where the game keeps it."""
        data = wc3[bc.WC3_RAM_SCRIPT + 4:bc.WC3_RAM_SCRIPT + 4 + bc.RAM_SCRIPT_DATA_BYTES]
        self.uc.mem_write(self.sb1 + bc.RAM_SCRIPT_IN_SB1 - 4, data)
        self.script_at = self.sb1 + bc.RAM_SCRIPT_IN_SB1
        self.before = bytes(self.uc.mem_read(EWRAM, 0x40000))
        return self.script_at

    # ScriptContext.scriptPtr lives in the game's memory, where the card's code reads it.
    @property
    def ptr(self):
        return self.read32(bc.SCRIPT_PTR)

    @ptr.setter
    def ptr(self, v):
        self.write32(bc.SCRIPT_PTR, v)

    def byte(self):
        v = self.read(self.ptr, 1)[0]
        self.ptr += 1
        return v

    def half(self):
        v = self.read16(self.ptr)
        self.ptr += 2
        return v

    def word(self):
        v = self.read32(self.ptr)
        self.ptr += 4
        return v

    def native(self, func):
        self.uc.reg_write(UC_ARM_REG_SP, STACK)
        self.uc.reg_write(UC_ARM_REG_LR, RETURN_TO | 1)
        kept = [0x44440000 + i for i in range(4)]
        for reg, v in zip((UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7), kept):
            self.uc.reg_write(reg, v)
        self.uc.emu_start(func, RETURN_TO, count=1000)
        assert self.uc.reg_read(UC_ARM_REG_SP) == STACK, 'the native code moved the stack'
        assert [self.uc.reg_read(r) for r in (UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6,
                                              UC_ARM_REG_R7)] == kept, 'the native code changed r4-r7'

    def run(self, answer=YES, steps=500):
        """Runs the script as trywondercardscript would, to its `end`."""
        self.ptr = self.script_at
        offset = 0
        comparison = 0
        for _ in range(steps):
            at = self.ptr
            op = self.byte()
            if op == 0x00:                                  # nop
                pass
            elif op == 0x02:                                # end
                assert not self.locked, 'ended without release'
                return
            elif op == 0x0F:                                # loadword
                index = self.byte()
                self.write32(bc.CONTEXT_DATA + 4 * index, self.word())
            elif op == 0x1F:                                # compare_ptr_to_value
                a = self.read(self.word(), 1)[0]
                comparison = compare(a, self.byte())
            elif op == 0x21:                                # compare_var_to_value
                var = self.half()
                comparison = compare(self.vars.get(var, 0), self.half())
            elif op == 0x23:                                # callnative
                self.native(self.word())
            elif op == 0x31:                                # playfanfare
                self.fanfares.append(self.half())
            elif op in (0x32, 0x5A, 0x66, 0x68, 0x6D):     # waitfanfare, faceplayer, waitmessage,
                pass                                        # closemessage, waitbuttonpress
            elif op == 0x6A:                                # lock
                self.locked = True
            elif op == 0x6C:                                # release
                self.locked = False
            elif op == 0x6E:                                # yesnobox
                self.byte(), self.byte()
                self.vars[bc.VAR_RESULT] = answer
            elif op == 0xB8:                                # setvaddress
                offset = self.word() - at
            elif op == 0xBB:                                # vgoto_if
                cond = self.byte()
                target = self.word() - offset
                if CONDITIONS[cond][comparison]:
                    self.ptr = target
            elif op == 0xBD:                                # vmessage
                self.messages.append(self.text(self.word() - offset))
            else:
                raise AssertionError(f'unexpected script command 0x{op:02x} at +0x{at - self.script_at:x}')
            assert self.script_at <= self.ptr < self.script_at + bc.RAM_SCRIPT_BYTES, \
                'the script left the RAM script'
        raise AssertionError('the script did not end')

    def changed(self):
        """EWRAM addresses whose bytes changed since install()."""
        after = bytes(self.uc.mem_read(EWRAM, 0x40000))
        return {EWRAM + i for i in range(len(after)) if after[i] != self.before[i]}


class CardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.script, cls.labels = bc.build_script()
        cls.card = bc.build_wonder_card()
        cls.wc3 = bc.build_wc3(cls.card, cls.script)
        cls.texts = {name: bytes(bc.encode_text(text)[:-1]) for name, text in bc.TEXTS.items()}

    def play(self, answer=YES, **kwargs):
        game = Game(**kwargs)
        game.install(self.wc3)
        game.run(answer)
        return game

    def test_sets_both_records_wherever_the_save_blocks_are(self):
        for sb_offset in range(0, SAVEBLOCK_MOVE_RANGE, 4):
            with self.subTest(sb_offset=sb_offset):
                for header in (b'BPRE', b'BPGE'):
                    game = self.play(header=header, sb_offset=sb_offset)
                    self.assertEqual(game.records(), TARGETS)
                    self.assertEqual(game.messages, [self.texts['ask'], self.texts['done']])
                    self.assertTrue(game.changed())
                    self.assertLessEqual(game.changed(), game.record_bytes())

    def test_keeps_higher_records(self):
        higher = {'jumps': 345, 'jump_score': 12345, 'berry_score': 98765, 'berries': 1234}
        game = self.play(**higher)
        self.assertEqual(game.records(), higher)
        self.assertEqual(game.changed(), set())
        # Each record on its own: one just under, one at, two above.
        start = {'jumps': 199, 'jump_score': 4000, 'berry_score': 0x10000 + 5, 'berries': 9999}
        game = self.play(**start)
        self.assertEqual(game.records(), {'jumps': 200, 'jump_score': 4000, 'berry_score': 0x10000 + 5,
                                          'berries': 9999})
        start = {'jumps': 200, 'jump_score': 3999, 'berry_score': 5999, 'berries': 12}
        game = self.play(**start)
        self.assertEqual(game.records(), TARGETS)

    def test_no_changes_nothing(self):
        game = self.play(answer=NO, jumps=7, jump_score=70, berry_score=80, berries=8)
        self.assertEqual(game.messages, [self.texts['ask'], self.texts['declined']])
        self.assertEqual(game.changed(), set())

    def test_refuses_other_games(self):
        for header, revision in [(b'BPRE', 0), (b'BPRE', 1), (b'BPGE', 1), (b'BPRJ', 10),
                                 (b'BPRF', 10), (b'BPEE', 0), (b'AXVE', 1)]:
            with self.subTest(header=header, revision=revision):
                game = self.play(header=header, revision=revision)
                self.assertEqual(game.messages, [self.texts['wrong_rom']])
                self.assertEqual(game.changed(), set())

    def test_native_code_is_aligned(self):
        self.assertEqual((bc.RAM_SCRIPT_IN_SB1 + self.labels['set_records']) % 4, 0)

    def test_fits(self):
        self.assertLessEqual(len(self.script), bc.RAM_SCRIPT_BYTES)

    def test_crc16_matches_the_game(self):
        # gCrc16Table's first row (src/util.c)
        self.assertEqual(bc.CRC16_TABLE[:8], [0x0000, 0x1189, 0x2312, 0x329B, 0x4624, 0x57AD, 0x6536, 0x74BF])

    def test_wc3(self):
        wc3 = self.wc3
        self.assertEqual(len(wc3), 0x58C)
        card = wc3[4:4 + bc.WONDER_CARD_BYTES]
        self.assertEqual(card, self.card)
        self.assertEqual(struct.unpack_from('<I', wc3, 0)[0], bc.crc16(card))
        # ValidateWonderCard
        flag_id, icon = struct.unpack_from('<HH', card)
        self.assertNotEqual(flag_id, 0)
        self.assertEqual(icon, 85)
        self.assertLess(card[8] & 3, 3)                     # type
        self.assertLess((card[8] >> 2) & 0xF, 8)            # bgType
        self.assertLess(card[8] >> 6, 3)                    # sendType
        self.assertLessEqual(card[9], 7)                    # maxStamps
        # RamScriptData, as ValidateRamScript wants it
        data = wc3[0x1A4:0x1A4 + bc.RAM_SCRIPT_DATA_BYTES]
        self.assertEqual(data[:4], bytes([51, 0xFF, 0xFF, 0xFF]))
        self.assertEqual(data[4:4 + len(self.script)], self.script)
        self.assertEqual(struct.unpack_from('<I', wc3, 0x1A0)[0], bc.crc16(data))

    def test_build_is_reproducible(self):
        path = os.path.join(bc.OUT_DIR, bc.OUT_NAME)
        with open(path, 'rb') as f:
            self.assertEqual(f.read(), self.wc3, f'{path} is stale: run tools/build_card.py')


if __name__ == '__main__':
    unittest.main()
