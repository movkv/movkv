.macro mix_word factor
    imul \factor, V
    mov V, %rcx
    shr $32, %rcx
    xor %rcx, V
.endm
// Hash [A,A+C) into V. Short keys keep FNV-1a. The last full word
// may overlap its predecessor. Fold once more for bucket selection.
// Clobbers A, C, E and rcx.
.macro hash_bytes
    cmp $8, C
    jb 3f
    movabs $KEY_FACTOR, E
    lea -8(A,C), C
    cmp C, A
    je 2f
1:  xor (A), V
    mix_word E
    add $8, A
    cmp C, A
    jb 1b
2:  xor (C), V
    mix_word E
    mix_word E
    jmp 5f
3:  test C, C
    je 5f
4:  xor (A), %al
    imul $16777619, V, V
    inc A
    dec C
    jne 4b
5:
.endm
// V = (V ^ the word at \ptr) * D, then V ^= V >> 32.
.macro hash_word ptr
    xor (\ptr), V
    mix_word D
.endm
