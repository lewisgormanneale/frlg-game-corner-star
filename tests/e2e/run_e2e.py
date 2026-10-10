#!/usr/bin/env python3
"""Plays the card in the real game, in mGBA (libmgba), with ROMs built from
pret/pokefirered, and diffs the saves the game writes:

    make firered_switch leafgreen_switch    # in a pokefirered checkout; also
    make firered_rev1                       # optional: a ROM the card must refuse
    python3 tests/e2e/run_e2e.py <pokefirered dir> [out dir]

Each run starts from a test save (tests/make_test_save.py) with the player
below the deliveryman in Viridian City's Pokemon Center and the card received.
The Switch ROMs save through the Switch emulator (swi 0x48/0x56/0x4C), which
harness.c does the way the Switch does, so their saves land in the flash and
can be dumped and decoded (tests/save_diff.py).

For each Switch ROM:

- Save diff, YES: save, talk to the deliveryman and answer YES, save again.
  Every byte that differs between the two saves must belong to a field on the
  ALLOWED list (the two records, play time, the saved-game count, the player's
  facing), and the records must be 200.
- Control: the same inputs and the same number of frames, answering NO. Its
  final save must differ from the YES run's in the two records and nothing else,
  which shows the other changes come from playing and saving, not the card.
- The YES run's save is loaded again after a reset; the records must be 200.
- Higher records stay; 199 and 12 become 200.
- The Trainer Card before and after, as PNGs (needs Pillow) in the out dir.

And on FireRed 1.1 for the GBA, if built: the card refuses, the save doesn't
change.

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
import save_diff  # noqa: E402

WC3 = os.path.join(ROOT, 'wc3', 'Joyful Game Corner Star.wc3')
SB2_PTR = 0x030042DC        # gSaveBlock2Ptr in both Switch ROMs
SB2_PTR_REV1 = 0x0300500C   # FireRed 1.1 (GBA)

BOOT = ['wait 200'] + ['tap A', 'wait 60'] * 6 + ['wait 140']
FACE_DELIVERYMAN = ['hold UP 3', 'wait 30']
TALK_YES = FACE_DELIVERYMAN + ['tap A', 'wait 60'] * 5 + ['wait 200', 'tap A', 'wait 60', 'tap A', 'wait 60']
TALK_NO = FACE_DELIVERYMAN + ['tap A', 'wait 60'] * 3 + ['tap DOWN', 'tap A', 'wait 60', 'tap A', 'wait 60']
SAVE_FIRST = ['tap START', 'tap DOWN', 'tap DOWN', 'tap A', 'wait 60', 'tap A', 'wait 60', 'tap A', 'wait 300']
SAVE_AGAIN = ['tap START', 'tap A', 'wait 60', 'tap A', 'wait 60', 'tap A', 'wait 300']  # cursor stays on SAVE
TRAINER_CARD_FIRST = ['tap START', 'tap DOWN', 'tap A', 'wait 150']   # BAG, then the player's name
TRAINER_CARD_AGAIN = ['tap START', 'tap A', 'wait 150']               # the menu remembers the cursor
CLOSE_TRAINER_CARD = ['tap B', 'wait 100', 'tap B', 'wait 60']

RECORD_FIELDS = {'pokeJump.jumpsInRow', 'berryPick.berriesPicked'}
# What may change between a save before talking to the deliveryman and one after.
ALLOWED = RECORD_FIELDS | {
    'playTimeHours', 'playTimeMinutes', 'playTimeSeconds', 'playTimeVBlanks',
    'gameStats (game stat 0 SAVED_GAME)',      # the second save counts itself
    'objectEvents+0x18', 'objectEvents+0x1C', 'objectEvents+0x20',   # objectEvents[0], the player,
}                                                                    # turning to the deliveryman
GAME_STAT_SAVED_GAME = 0


def frames(commands):
    """How many frames a command list runs (harness.c: tap is 6 + 24)."""
    total = 0
    for command in commands:
        parts = command.split()
        if parts[0] == 'wait':
            total += int(parts[1])
        elif parts[0] == 'hold':
            total += int(parts[2])
        elif parts[0] == 'tap':
            total += 30
    return total


def records(sb2_ptr):
    return [f'peekptr16 {sb2_ptr:#x} 0xB00', f'peekptr16 {sb2_ptr:#x} 0xB14']


def build_harness(workdir):
    exe = os.path.join(workdir, 'harness')
    subprocess.run(['cc', '-O2', '-Wall', '-o', exe, os.path.join(HERE, 'harness.c'), '-lmgba'], check=True)
    return exe


def play(harness, rom, commands, jumps, berries, workdir):
    """Runs the commands from a fresh test save; returns the peeked values."""
    with open(WC3, 'rb') as f:
        save = make_test_save.make_save(f.read(), jumps, berries)
    save_path = os.path.join(workdir, 'test.sav')
    with open(save_path, 'wb') as f:
        f.write(save)
    out = subprocess.run([harness, rom, save_path], input='\n'.join(commands) + '\n',
                         capture_output=True, text=True, check=True).stdout
    return [int(v) for v in re.findall(r'^peek\S* \S+ = (\d+)$', out, re.M)]


def decoded(path):
    with open(path, 'rb') as f:
        return save_diff.decode(f.read())


def describe(changes):
    return [f'{block}+0x{at:04X} {name}: {old.hex()} -> {new.hex()}' for block, at, _, name, old, new in changes]


def to_png(ppm, png):
    from PIL import Image
    Image.open(ppm).save(png)
    os.remove(ppm)


def main():
    pokefirered = sys.argv[1]
    out_dir = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, 'tests', 'e2e', 'out')
    os.makedirs(out_dir, exist_ok=True)
    failures = 0

    def check(name, ok, detail=''):
        nonlocal failures
        failures += not ok
        print(f'{"ok  " if ok else "FAIL"} {name}' + (f': {detail}' if detail else ''))

    with tempfile.TemporaryDirectory() as workdir:
        harness = build_harness(workdir)
        dump = lambda name: os.path.join(workdir, name)  # noqa: E731

        for name in ('pokefirered_switch', 'pokeleafgreen_switch'):
            rom = os.path.join(pokefirered, f'{name}.gba')

            # Save, talk (YES or NO), save. Both runs take the same frames.
            talk_no = TALK_NO + [f'wait {frames(TALK_YES) - frames(TALK_NO)}']
            assert frames(talk_no) == frames(TALK_YES)
            for answer, talk in (('yes', TALK_YES), ('no', talk_no)):
                play(harness, rom, BOOT + SAVE_FIRST + [f'dumpsave {dump(f"{answer}-0.sav")}'] + talk
                     + SAVE_AGAIN + [f'dumpsave {dump(f"{answer}-1.sav")}'], 0, 0, workdir)
            yes0, yes1, no0, no1 = (decoded(dump(f)) for f in ('yes-0.sav', 'yes-1.sav', 'no-0.sav', 'no-1.sav'))

            changes = save_diff.diff(yes0, yes1)
            unexpected = [c for c in changes if c[3] not in ALLOWED]
            check(f'{name}: save diff around the card holds only allowed fields', not unexpected,
                  '; '.join(describe(unexpected or changes)))
            got = {c[3] for c in changes}
            check(f'{name}: both records changed in the save', RECORD_FIELDS <= got)
            sb2 = yes1['SaveBlock2']
            check(f'{name}: saved records are 200',
                  (sb2[0xB00] | sb2[0xB01] << 8, sb2[0xB14] | sb2[0xB15] << 8) == (200, 200))
            stats = [save_diff.game_stats(s['SaveBlock1'], s['SaveBlock2'])[GAME_STAT_SAVED_GAME] for s in (yes0, yes1)]
            check(f'{name}: saved-game count went up by one', stats[1] == stats[0] + 1, f'{stats[0]} -> {stats[1]}')

            changes = save_diff.diff(no1, yes1)
            check(f'{name}: YES vs NO control, final saves differ only in the records',
                  {c[3] for c in changes} == RECORD_FIELDS and len(changes) == 2, '; '.join(describe(changes)))
            changes = save_diff.diff(no0, no1)
            check(f'{name}: NO run, records not in the save diff', not RECORD_FIELDS & {c[3] for c in changes})
            check(f'{name}: both runs saved the same first save', not save_diff.diff(yes0, no0))

            # The YES run's save, loaded again.
            got = play(harness, rom, BOOT + TALK_YES + SAVE_FIRST + ['reset'] + BOOT + records(SB2_PTR), 0, 0, workdir)
            check(f'{name}: records 200 after save, reset and Continue', got == [200, 200], str(got))

            got = play(harness, rom, BOOT + TALK_YES + records(SB2_PTR), 345, 1234, workdir)
            check(f'{name}: higher records stay', got == [345, 1234], str(got))
            got = play(harness, rom, BOOT + TALK_YES + records(SB2_PTR), 199, 12, workdir)
            check(f'{name}: 199 and 12 become 200', got == [200, 200], str(got))

            before = os.path.join(out_dir, f'{name}-before.ppm')
            after = os.path.join(out_dir, f'{name}-after.ppm')
            play(harness, rom, BOOT + TRAINER_CARD_FIRST + [f'shot {before}'] + CLOSE_TRAINER_CARD + TALK_YES
                 + TRAINER_CARD_AGAIN + [f'shot {after}'], 0, 0, workdir)
            to_png(before, before[:-4] + '.png')
            to_png(after, after[:-4] + '.png')

        rev1 = os.path.join(pokefirered, 'pokefirered_rev1.gba')
        if os.path.exists(rev1):
            shot = os.path.join(out_dir, 'pokefirered_rev1-refused.ppm')
            play(harness, rev1, BOOT + SAVE_FIRST + [f'dumpsave {dump("rev1-0.sav")}'] + FACE_DELIVERYMAN
                 + ['tap A', 'wait 90', f'shot {shot}', 'tap A', 'wait 60'] + SAVE_AGAIN
                 + [f'dumpsave {dump("rev1-1.sav")}'], 0, 0, workdir)
            changes = save_diff.diff(decoded(dump('rev1-0.sav')), decoded(dump('rev1-1.sav')))
            check('pokefirered_rev1 (GBA): refused, records not in the save diff',
                  not RECORD_FIELDS & {c[3] for c in changes} and {c[3] for c in changes} <= ALLOWED,
                  '; '.join(describe(changes)))
            to_png(shot, shot[:-4] + '.png')
        else:
            print(f'skip pokefirered_rev1: no {rev1}')

    print(f'screenshots in {out_dir}')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
