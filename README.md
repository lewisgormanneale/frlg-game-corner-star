# Joyful Game Corner Star: a Wonder Card for FireRed/LeafGreen on Switch

A Gen 3 Mystery Gift Wonder Card ([`wc3/Joyful Game Corner Star.wc3`](wc3)) for the
Nintendo Switch release of Pokémon FireRed and LeafGreen (English). The green deliveryman
upstairs in any Pokémon Center asks first, then raises the save's **Pokémon Jump** and
**Dodrio Berry Picking** records to 200. That is what the Trainer Card's minigame star
needs, without the Wireless Adapter and the 2–5 players.

![The Trainer Card before (blue, no star) and after the card (green, one star), in FireRed for Switch](docs/trainer-card-before-after.png)

*The real Switch FireRed ROM in mGBA, before and after talking to the deliveryman.*

## Using it

You need the [GB-Link Switch](https://switch.gblink.io) setup for Mystery Gift: an ESP32
board (the ESP32-S3 works) flashed from that page, and your Switch's `prod.keys`. You
don't need a GB-Link adapter.

1. **Unlock Mystery Gift in the game, once.** Get the Pokédex, then at any Poké Mart
   counter fill in the questionnaire with LINK TOGETHER WITH ALL, and save.
2. **Back up your save first.** On <https://switch.gblink.io/#gift>, *Back up the save*
   copies the Switch's save to a `.sav` file over the same Mystery Gift link. See
   [Safety](#safety).
3. **Send the card.** On the Mystery Gift card on that page, drop
   `wc3/Joyful Game Corner Star.wc3` (or click to choose it) and press *Start*. On the
   Switch: MYSTERY GIFT on the main menu → WONDER CARDS → FRIEND → GBLINK.
4. **Use it.** Go upstairs in any Pokémon Center and talk to the deliveryman in green.
   Answer YES.
5. **Save the game.** Then open the Trainer Card from the START menu (your name).

The card checks the game before it changes anything. On any game other than the Switch's
English FireRed or LeafGreen, the deliveryman says the gift doesn't work there.
Answering NO changes nothing. You can talk to him again, and a record that is already
200 or higher is left as it is. The card stays until you receive a different one.

## What the star needs

`src/trainer_card.c`, `TrainerCard_GenerateCardForLinkPlayer`, works the stars out from
the save each time the card is shown:

```c
trainerCard->berriesPicked = gSaveBlock2Ptr->berryPick.berriesPicked;
trainerCard->jumpsInRow    = gSaveBlock2Ptr->pokeJump.jumpsInRow;
...
if (trainerCard->berriesPicked >= 200 && trainerCard->jumpsInRow >= 200)
    trainerCard->rse.stars++;
```

| Record | Field | Offset in SaveBlock2 | Type |
| --- | --- | --- | --- |
| Pokémon Jump, jumps in a row | `pokeJump.jumpsInRow` | `0xB00` | u16, max 9999 |
| Dodrio Berry Picking, berries picked | `berryPick.berriesPicked` | `0xB14` | u16, max 9999 |

Neither field is encrypted (the save's encryption key covers money, coins, items, berry
powder, game stats and Trainer Tower times, not these), and nothing else is stored for
the star. The minigames write the same fields (`TryUpdateRecords` in `pokemon_jump.c` and `dodrio_berry_picking.c`), so after the card
the save looks like one where you jumped 200 times and picked 200 berries. The other
records (best scores, excellents in a row) stay as they were. The other FRLG stars are
for the Hall of Fame, the Kanto Pokédex and the National Pokédex. Each star changes the
card's colour: blue, green, bronze, silver, gold.

## Answers to the open questions

**1. Is the Switch build the stock English ROM?** No. It is its own revision of the
English ROM: game codes `BPRE`/`BPGE`, header revision byte `0x0A` (revision 10, "1.10")
where the GBA carts have 0 or 1. pret/pokefirered builds both Switch ROMs byte for byte
(`make firered_switch leafgreen_switch`, SHA-1 `baa452d0…` and `62b9fc77…`). The
`#if REVISION >= 0xA` changes are mostly for the Switch's emulator ("Sloop") and its
wireless:

- **Saving goes through the emulator.** `save.c` calls `svc_WriteSector`,
  `svc_ReplaceSector` and `svc_FinishSave` (SWIs the Switch's emulator handles) instead of
  programming flash. `MoveSaveBlocks_ResetHeap` also tells the emulator where SaveBlock2
  is (`svc_SetSaveBlock2`).
- **Wireless** (`link.c`, `link_rfu_2.c`, `librfu_rfu.c`, …) goes over the Switch's local
  wireless, which is what lets GB-Link's ESP32 join it.
- **Addresses moved.** With the code changes, RAM and ROM addresses differ from the GBA
  revisions. For example, the script context is at `0x03000FB0` on Switch and
  `0x03000EB0` on FireRed 1.1, and `gSaveBlock2Ptr` is at `0x030042DC` versus
  `0x0300500C`.

That last point is what "built for the Switch" means for the GB-Link Team cards: most
carry Thumb code that uses the game's addresses, so each is built per ROM from pret's
Switch builds (`cards/roms.mjs` in
[GB-Link-Switch-LDN](https://github.com/GB-Link/GB-Link-Switch-LDN/tree/main/cards)), and
each checks the ROM header first. A card without native code, such as Nintendo's Aurora
Ticket, works on every revision. This card's addresses happen to be the same in Switch
FireRed and LeafGreen, so one `.wc3` serves both.

**2. Exact fields and thresholds.** See [What the star needs](#what-the-star-needs): both
u16 values `>= 200`, read live from SaveBlock2 when the card is drawn.

**3. The `.wc3` format.** A `.wc3` (the format of PKHeX's WC3 plugin and the Mystery Gift
Tool) is 0x58C bytes and copies the save's own layout:

| Offset | Size | What |
| --- | --- | --- |
| `0x000` | 4 | CRC16 of the Wonder Card |
| `0x004` | 332 | `struct WonderCard`: flagId (nonzero), iconSpecies, idNumber, type/bgType/sendType, maxStamps, then title, subtitle, 4 body lines and 2 footer lines of 40 bytes each |
| `0x150` | 4 + 36 | CRC16, then `struct WonderCardMetadata` (unused by gift cards) |
| `0x1A0` | 4 | CRC16 of the RAM script data |
| `0x1A4` | 1000 | `struct RamScriptData`: magic 51, map group, map number, object id (`0xFF 0xFF 0xFF`: the deliveryman), then **at most 995 bytes of script**, padded to 1000 |

The checksum is `CalcCRC16WithTable` (`src/util.c`): reflected CCITT, seed `0x1121`,
inverted. The game checks the card with `ValidateWonderCard` (nonzero flagId, type < 3,
bgType < 8, sendType < 3, maxStamps ≤ 7) and the script with `ValidateRamScript` (magic,
`MAP_UNDEFINED`, object `0xFF`, CRC over the 1000 bytes) every time you talk to the
deliveryman (`trywondercardscript`). Over Mystery Gift the page sends only the card and
the script, and the game computes both CRCs itself when it stores them (`SaveWonderCard`,
`InitRamScript`), so the CRCs in the file matter only to save editors. This card's
script uses 547 of the 995 bytes.

**4. Does the script run from a stable RAM location?** It runs in place from
`gSaveBlock1Ptr->ramScript.data.script`, SaveBlock1 + `0x3624`. SaveBlock1 moves by a
random multiple of 4 (0–124 bytes) whenever the game returns to the overworld from a menu,
battle or scene (`MoveSaveBlocks_ResetHeap` → `SetSaveBlocksPointers`). Within one
conversation that stays on the overworld (messages, a YES/NO box) it doesn't move, so a
script that doesn't open a menu or scene can run code from itself. Its address isn't
known when the card is built, though, so `callnative` can't name it directly.

## How the card works

The RAM script ([`tools/build_card.py`](tools/build_card.py)):

1. `setvaddress` so `vgoto`/`vmessage` can use script-relative addresses, then `lock`,
   `faceplayer`.
2. Checks the ROM header with `compare_ptr_to_value`: `BP`, then `R` or `G`, then `E`
   (English), and revision byte `0x0A`. Anything else goes to "This gift only works with
   the Switch's FireRed and LeafGreen."
3. Asks with a YES/NO box. NO ends there.
4. `loadword`s a 16-byte trampoline ([`card/trampoline.s`](card/trampoline.s)) into the
   script context's own scratch registers, `sGlobalScriptContext.data[0..3]` at the fixed
   address `0x03001014`, and `callnative`s it. The trampoline reads
   `sGlobalScriptContext.scriptPtr`, which now points just past the callnative's operand,
   and jumps there.
5. The code there, [`card/set_records.s`](card/set_records.s), sits in the script, 4-byte
   aligned. It first moves `scriptPtr` past itself, then loads `gSaveBlock2Ptr` and
   raises `jumpsInRow` and `berriesPicked` to 200 if they are lower. It uses only r0–r3,
   returns with `bx lr`, and the script carries on with a fanfare and "Save the game to
   keep them".

Why this way:

- **No free RAM is needed.** The free EWRAM after the game's data (`0x0203FBAC` up) is
  where GB-Link's speed, shiny and other "until reset" cards keep their hooks. Writing
  code there could crash a session where one of those is on. The script context's data
  registers belong to the running script.
- **Nothing depends on what the compiler left in registers.** The code finds itself
  through the script context's fixed address, not through `ScrCmd_callnative`'s leftover
  r2/r3.
- **Self-modifying script** (option 2 in the plan) would need SaveBlock1's address to
  patch the script itself, the same problem again.

The addresses (`sGlobalScriptContext`, `gSaveBlock2Ptr`, `gSaveBlock1`) come from pret's
Switch builds; [`tools/symbols.sh`](tools/symbols.sh) prints them.

## Building

Needs Python 3 and the `arm-none-eabi` binutils (Ubuntu: `binutils-arm-none-eabi`).

```
python3 tools/build_card.py      # writes wc3/Joyful Game Corner Star.wc3
```

The build is reproducible: the unit tests check that the committed `.wc3` matches.

## Testing

**Unit tests** (`pip install unicorn`):

```
python3 tests/test_card.py
```

These run the card's script on a small model of the game's script engine (the commands it
uses, as `src/scrcmd.c` does them), with SaveBlock1 at each of its 32 possible offsets,
and run the Thumb code on an emulated ARM CPU (Unicorn) with the Switch addresses. They
check: both records reach 200; higher records stay; NO and other ROMs (GBA 1.0/1.1,
Japanese, French, Emerald, Ruby) change nothing; no other byte of EWRAM changes; r4–r7
and the stack are kept; the code is aligned; the script fits; and the `.wc3` CRCs and
layout are right.

**In the real game** (libmgba, a C compiler, Pillow, and ROMs you build yourself from
[pret/pokefirered](https://github.com/pret/pokefirered) with
[agbcc](https://github.com/pret/agbcc)):

```
make firered_switch leafgreen_switch firered_rev1      # in pokefirered
python3 tests/e2e/run_e2e.py <pokefirered dir>
```

[`tests/make_test_save.py`](tests/make_test_save.py) writes a bare save that puts a
player below the deliveryman in Viridian City's Pokémon Center with the card already
received. [`tests/e2e/harness.c`](tests/e2e/harness.c) boots the ROM in mGBA and plays the
button presses. Results on both Switch ROMs:

```
ok   pokefirered_switch: YES sets the records: [0, 0, 200, 200]
ok   pokefirered_switch: NO leaves them: [7, 8]
ok   pokefirered_switch: higher records stay: [345, 1234]
ok   pokefirered_switch: 199 and 12 become 200: [200, 200]
ok   pokeleafgreen_switch: YES sets the records: [0, 0, 200, 200]
ok   pokeleafgreen_switch: NO leaves them: [7, 8]
ok   pokeleafgreen_switch: higher records stay: [345, 1234]
ok   pokeleafgreen_switch: 199 and 12 become 200: [200, 200]
ok   pokefirered_rev1 (GBA): refused, records unchanged: [0, 0]
```

Two limits of testing in mGBA:

- **Saving in the game does nothing with the Switch ROMs.** They save through the Switch
  emulator's SWIs, which mGBA doesn't have. The game says it saved, but nothing persists.
  The Trainer Card reads the records from RAM, so the star still shows, and RAM is what
  a save on the Switch writes. To test saving in an emulator you would need a GBA-revision
  build of the card, which this repo doesn't make.
- **Mystery Gift itself can't be tested.** FireRed/LeafGreen's Mystery Gift needs the
  Wireless Adapter, so the test save has the card put in directly, the way PKHeX or the
  Mystery Gift Tool would.

What hasn't been tested is the card on real Switch hardware.

## Safety

- The code writes two u16 values in SaveBlock2, only to raise them, and only after the
  ROM header check and your YES. The unit tests check that no other byte changes.
- Back up first anyway: *Back up the save* on the GB-Link Switch page copies the save to a
  `.sav` over Mystery Gift, and *Restore a save* writes it back.
- Receiving this card replaces the Wonder Card you have now, as any card does.
- Use it only on the Switch's English FireRed or LeafGreen. The card refuses anything else.

## Credits

The `.wc3` layout, the Switch Mystery Gift route and the "check the ROM, carry native
code" approach follow [gblink-wondercards](https://github.com/GB-Link/gblink-wondercards)
and [GB-Link-Switch-LDN](https://github.com/GB-Link/GB-Link-Switch-LDN). This repo's code
is written from scratch against [pret/pokefirered](https://github.com/pret/pokefirered).
