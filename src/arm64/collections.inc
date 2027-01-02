// Advance over a validated entry using both 32-bit lengths.
.macro advance_pair
    ldp w6, w3, [P], #PAIR
    add V, V, D
    add P, P, V
.endm

// Only for names in INPUT, WORK or heap, each followed by mapped space.
.macro field_start
    ldr x10, [E]
    lsl x11, F, #3
    neg x11, x11
    cmp F, #8
    csel x11, x11, xzr, lo
.endm
.macro field_compare
    ldr x7, [P, #PAIR]
    eor x7, x7, x10
    lsl x7, x7, x11
    cmp x7, #0
.endm
