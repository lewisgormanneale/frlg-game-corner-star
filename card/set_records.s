@ Raises the Pokémon Jump and Dodrio Berry Picking records to 200, what the
@ Trainer Card's minigame star needs (TrainerCard_GenerateCardForLinkPlayer:
@ berryPick.berriesPicked >= 200 && pokeJump.jumpsInRow >= 200). A record
@ already at 200 or more is left as it is.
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

    .equ POKE_JUMP, 0xB00               @ SaveBlock2.pokeJump
    .equ JUMPS_IN_ROW, 0x00             @ pokeJump.jumpsInRow, u16
    .equ BERRIES_PICKED, 0x14           @ berryPick (0xB10).berriesPicked, u16, from pokeJump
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
    bx lr

    .align 2
p_script_ptr: .word SCRIPT_PTR
p_sb2_ptr:    .word SB2_PTR
poke_jump:    .word POKE_JUMP
resume:
