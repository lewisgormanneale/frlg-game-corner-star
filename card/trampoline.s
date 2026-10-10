@ The trampoline: 16 bytes the card's script loads into the script context's
@ data registers (sGlobalScriptContext.data[0..3]) with `loadword`, then runs
@ with `callnative`. It jumps to the Thumb code that sits in the RAM script
@ right after the callnative's operand.
@
@ The RAM script lives in SaveBlock1, which the game moves around EWRAM, so
@ the code's address isn't known when the card is built. The trampoline reads
@ it from the script context instead: after `callnative <addr>` the script
@ pointer points just past <addr>, at the code.
@
@ Parameters (--defsym): SCRIPT_PTR (&sGlobalScriptContext.scriptPtr).

    .syntax unified
    .thumb
    .text
    .align 2

trampoline:
    ldr r0, p_script_ptr        @ &sGlobalScriptContext.scriptPtr
    ldr r0, [r0]                @ the code, after the callnative
    adds r0, #1                 @ Thumb
    bx r0
    nop
    nop
p_script_ptr: .word SCRIPT_PTR
