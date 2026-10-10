@ Raises the Pokémon Jump and Dodrio Berry Picking records to what one
@ 200-jump and one 200-berry game would leave:
@
@   pokeJump.jumpsInRow       200    the Trainer Card's minigame star needs
@   berryPick.berriesPicked   200    both (TrainerCard_GenerateCardForLinkPlayer)
@   pokeJump.bestJumpScore    4000   10 a jump, plus bonuses for jumping in sync
@   berryPick.bestScore       6000   about what 200 berries score (README)
@
@ Each is raised on its own, like the minigames' TryUpdateRecords do; a record
@ already at its value or more is left as it is.
@
@ Runs in place, from the RAM script, entered through trampoline.s. It first
@ moves the script pointer past itself, to `resume`, so the script carries on
@ with the command after this code. It must start on a 4-byte boundary in the
@ RAM script, which is 4-byte aligned in RAM, for its literal pool.
@
@ Called by ScrCmd_callnative (through _call_via_r0) like a C function: uses
@ only r0-r3 and returns with bx lr.
@
@ Parameters (--defsym): SCRIPT_PTR (&sGlobalScriptContext.scriptPtr) and
@ SB2_PTR (&gSaveBlock2Ptr).

    .syntax unified
    .thumb
    .text
    .align 2

    .equ POKE_JUMP, 0xB00               @ SaveBlock2.pokeJump; offsets below are from it
    .equ JUMPS_IN_ROW, 0x00             @ pokeJump.jumpsInRow, u16
    .equ BEST_JUMP_SCORE, 0x0C          @ pokeJump.bestJumpScore, u32
    .equ BERRY_BEST_SCORE, 0x10         @ berryPick (0xB10).bestScore, u32
    .equ BERRIES_PICKED, 0x14           @ berryPick.berriesPicked, u16
    .equ TARGET, 200

set_records:
    ldr r3, p_script_ptr
    ldr r0, [r3]                        @ = set_records
    adds r0, #(resume - set_records)
    str r0, [r3]                        @ the script resumes after this code

    ldr r0, p_sb2_ptr
    ldr r0, [r0]                        @ gSaveBlock2Ptr
    ldr r1, poke_jump
    adds r0, r0, r1                     @ &gSaveBlock2Ptr->pokeJump
    movs r2, #TARGET

    ldrh r1, [r0, #JUMPS_IN_ROW]
    cmp r1, r2
    bhs 1f
    strh r2, [r0, #JUMPS_IN_ROW]
1:
    ldrh r1, [r0, #BERRIES_PICKED]
    cmp r1, r2
    bhs 2f
    strh r2, [r0, #BERRIES_PICKED]
2:
    ldr r2, best_jump_score
    ldr r1, [r0, #BEST_JUMP_SCORE]
    cmp r1, r2
    bhs 3f
    str r2, [r0, #BEST_JUMP_SCORE]
3:
    ldr r2, berry_best_score
    ldr r1, [r0, #BERRY_BEST_SCORE]
    cmp r1, r2
    bhs 4f
    str r2, [r0, #BERRY_BEST_SCORE]
4:
    bx lr

    .align 2
p_script_ptr:     .word SCRIPT_PTR
p_sb2_ptr:        .word SB2_PTR
poke_jump:        .word POKE_JUMP
best_jump_score:  .word 4000
berry_best_score: .word 6000
resume:
