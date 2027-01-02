// Validated entries fit in 32 bits. Keep pair_size wide for untrusted snapshots.
.macro advance_pair
    mov (P), %eax
    add 4(P), %eax
    lea PAIR(P,V), P
.endm

// Only for names in INPUT, WORK or heap, each followed by mapped space.
.macro field_start
    mov (E), %r11
.endm
.macro field_compare
    mov PAIR(P), V
    xor %r11, V
    cmp $8, C
    jae 1f
    mov %edx, %ecx
    neg %ecx
    shl $3, %ecx
    shl %cl, V
1:  test V, V
.endm
