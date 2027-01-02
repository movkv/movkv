.macro mix_word factor
    mul V, V, \factor
    eor V, V, V, lsr #32
.endm
// Hash [A,A+C) into V. Short keys keep FNV-1a. The last full word
// may overlap its predecessor. Fold once more for bucket selection.
// Clobbers A, C, x7 and x8.
.macro hash_bytes
    cmp C, #8
    b.lo 3f
    ldr x8, =KEY_FACTOR
    sub C, C, #8
    add C, A, C
    cmp A, C
    b.eq 2f
1:  ldr x7, [A], #8
    eor V, V, x7
    mix_word x8
    cmp A, C
    b.lo 1b
2:  ldr x7, [C]
    eor V, V, x7
    mix_word x8
    mix_word x8
    b 5f
3:  cbz C, 5f
    num x8, 16777619
4:  ldrb w7, [A], #1
    eor V, V, x7
    mul V, V, x8
    subs C, C, #1
    b.ne 4b
5:
.endm
// V = (V ^ the word at \ptr) * D, then V ^= V >> 32.
.macro hash_word ptr
    ldr x7, [\ptr]
    eor V, V, x7
    mix_word D
.endm
