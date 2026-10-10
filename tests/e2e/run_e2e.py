#!/usr/bin/env python3
"""Plays the card in the real game, in mGBA (libmgba), with ROMs built from
pret/pokefirered:

    make firered_switch leafgreen_switch    # in a pokefirered checkout; also
    make firered_rev1                       # optional: a ROM the card must refuse
    python3 tests/e2e/run_e2e.py <pokefirered dir> [out dir]

For each ROM it makes a test save (tests/make_test_save.py) that puts the
player below the deliveryman in Viridian City's Pokemon Center with the card,
talks to him, and checks the records in RAM afterwards. It writes the Trainer
Card before and after as PNGs (needs Pillow) to the out dir.

The Switch ROMs save through the Switch emulator's own services
(svc_WriteSector, src/save.c), which mGBA doesn't have, so saving in the game
does nothing here; the Trainer Card reads the records from RAM, which is what
the save would write.

Needs libmgba-dev and a C compiler.
"""

import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'tests'))
import make_test_save  # noqa: E402

WC3 = os.path.join(ROOT, 'wc3', 'Joyful Game Corner Star.wc3')
SB2_PTR = 0x030042DC        # gSaveBlock2Ptr, the same in every FireRed/LeafGreen revision here
SB2_PTR_REV1 = 0x0300500C   # FireRed 1.1 (GBA)

BOOT = ['wait 200'] + ['tap A', 'wait 60'] * 6 + ['wait 140']
FACE_DELIVERYMAN = ['hold UP 3', 'wait 30']
TALK_YES = FACE_DELIVERYMAN + ['tap A', 'wait 60'] * 5 + ['wait 200', 'tap A', 'wait 60', 'tap A', 'wait 60']
TALK_NO = FACE_DELIVERYMAN + ['tap A', 'wait 60'] * 3 + ['tap DOWN', 'tap A', 'wait 60', 'tap A', 'wait 60']
TALK_WRONG_ROM = FACE_DELIVERYMAN + ['tap A', 'wait 90', 'tap A', 'wait 60']
TRAINER_CARD_FIRST = ['tap START', 'tap DOWN', 'tap A', 'wait 150']   # BAG, then the player's name
TRAINER_CARD_AGAIN = ['tap START', 'tap A', 'wait 150']               # the menu remembers the cursor
CLOSE_TRAINER_CARD = ['tap B', 'wait 100', 'tap B', 'wait 60']


def records(sb2_ptr):
    return [f'peekptr16 {sb2_ptr:#x} 0xB00', f'peekptr16 {sb2_ptr:#x} 0xB14']


def build_harness(workdir):
    exe = os.path.join(workdir, 'harness')
    subprocess.run(['cc', '-O2', '-Wall', '-o', exe, os.path.join(HERE, 'harness.c'), '-lmgba'], check=True)
    return exe


def play(harness, rom, commands, jumps, berries, workdir):
    with open(WC3, 'rb') as f:
        save = make_test_save.make_save(f.read(), jumps, berries)
    save_path = os.path.join(workdir, 'test.sav')
    with open(save_path, 'wb') as f:
        f.write(save)
    out = subprocess.run([harness, rom, save_path], input='\n'.join(commands) + '\n',
                         capture_output=True, text=True, check=True).stdout
    return [int(v) for v in re.findall(r'= (\d+)$', out, re.M)]


def to_png(ppm, png):
    from PIL import Image
    Image.open(ppm).save(png)
    os.remove(ppm)


def main():
    pokefirered = sys.argv[1]
    out_dir = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, 'tests', 'e2e', 'out')
    os.makedirs(out_dir, exist_ok=True)
    failures = 0

    def check(name, got, want):
        nonlocal failures
        ok = got == want
        failures += not ok
        print(f'{"ok  " if ok else "FAIL"} {name}: {got}' + ('' if ok else f', want {want}'))

    with tempfile.TemporaryDirectory() as workdir:
        harness = build_harness(workdir)
        for name in ('pokefirered_switch', 'pokeleafgreen_switch'):
            rom = os.path.join(pokefirered, f'{name}.gba')
            before = os.path.join(out_dir, f'{name}-before.ppm')
            after = os.path.join(out_dir, f'{name}-after.ppm')
            got = play(harness, rom, BOOT + records(SB2_PTR) + TRAINER_CARD_FIRST + [f'shot {before}']
                       + CLOSE_TRAINER_CARD + TALK_YES + records(SB2_PTR) + TRAINER_CARD_AGAIN
                       + [f'shot {after}'], 0, 0, workdir)
            check(f'{name}: YES sets the records', got, [0, 0, 200, 200])
            to_png(before, before[:-4] + '.png')
            to_png(after, after[:-4] + '.png')

            got = play(harness, rom, BOOT + TALK_NO + records(SB2_PTR), 7, 8, workdir)
            check(f'{name}: NO leaves them', got, [7, 8])

            got = play(harness, rom, BOOT + TALK_YES + records(SB2_PTR), 345, 1234, workdir)
            check(f'{name}: higher records stay', got, [345, 1234])

            got = play(harness, rom, BOOT + TALK_YES + records(SB2_PTR), 199, 12, workdir)
            check(f'{name}: 199 and 12 become 200', got, [200, 200])

        rev1 = os.path.join(pokefirered, 'pokefirered_rev1.gba')
        if os.path.exists(rev1):
            shot = os.path.join(out_dir, 'pokefirered_rev1-refused.ppm')
            got = play(harness, rev1, BOOT + FACE_DELIVERYMAN + ['tap A', 'wait 90', f'shot {shot}', 'tap A',
                                                                 'wait 60'] + records(SB2_PTR_REV1),
                       0, 0, workdir)
            check('pokefirered_rev1 (GBA): refused, records unchanged', got, [0, 0])
            to_png(shot, shot[:-4] + '.png')
        else:
            print(f'skip pokefirered_rev1: no {rev1}')

    print(f'screenshots in {out_dir}')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
