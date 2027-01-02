.macro fold_ascii
    orr V, V, #0x2020202020202020
.endm
.macro trim_name length
    .if \length < 8
        mask V, (1 << (8*\length)) - 1
    .endif
.endm
.macro compare_name value
    ldr D, =\value                  // one literal instead of 3-4 movz/movk
    cmp V, D
.endm
.macro lower_word ptr
    ldr w6, [\ptr]
    orr w6, w6, #0x20202020
.endm

// Replace the first letter with C after computing (first ^ second ^ C) & 31.
// Keep the table base in x10 through jump_command.
.macro command_group
    and w7, w6, #255
    sub w7, w7, #97
    cmp w7, #25
    b.hi reply_unknown
    eor w7, w6, w6, lsr #8
    eor w7, w7, w2
    and w7, w7, #31
    bfi V, C, #0, #8
    adr x10, command_table
    add x7, x10, x7, lsl #1
    ldrh w1, [x7]
    ldrh w5, [x7, #2]
    add B, x10, B
    add F, x10, F
.endm
.macro compare_command_byte
    ldrb w7, [A,D]
    ldrb w8, [B,D]
    orr w7, w7, #32
    cmp w7, w8
.endm
.macro jump_command
    ldrsh x7, [B,C]
    add x7, x10, x7
    br x7
.endm
