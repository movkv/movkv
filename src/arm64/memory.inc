.macro load dst, base, off
    ldr \dst, [\base, #(\off)]
.endm
.macro store src, base, off
    str \src, [\base, #(\off)]
.endm
// W writes zero-extend into X. Resolve the matching W register during
// assembly instead of transferring each load or store through x7.
.macro narrow op, reg, base, off=0
    .irp n, 0,1,2,3,4,5,6,19,20,21,22,23,24
        .ifc \reg,x\n
            narrow_reg .req w\n
        .endif
    .endr
    \op narrow_reg, [\base, #(\off)]
    .unreq narrow_reg
.endm
// x86 loads in sequence. Both targets require distinct destinations.
.macro load_pair first, second, base, off
    .ifc \first,\base
        .error "first load would overwrite the base"
    .endif
    .ifc \first,\second
        .error "load_pair needs two different destinations"
    .endif
    ldp \first, \second, [\base, #(\off)]
.endm
.macro store_pair first, second, base, off
    stp \first, \second, [\base, #(\off)]
.endm
.macro load16 dst, base, off
    narrow ldrh, \dst, \base, \off
.endm
.macro load32 dst, base, off
    narrow ldr, \dst, \base, \off
.endm
.macro store32 src, base, off
    narrow str, \src, \base, \off
.endm
.macro read8 dst, ptr, off=0
    narrow ldrb, \dst, \ptr, \off
.endm
.macro write8 src, ptr
    narrow strb, \src, \ptr
.endm
// Both targets are little-endian and accept unaligned halfwords.
.macro crlf ptr
    mov w7, #0x0a0d
    strh w7, [\ptr], #2
.endm
.macro put8 value, ptr
    mov w7, #(\value)
    strb w7, [\ptr]
.endm

// Copy C bytes B -> A, advancing both pointers. Only forward overlap is used.
.macro copy
    mov x9, x30
    bl copy_bytes
    mov x30, x9
.endm
// Set Z for equality and advance A and B on a match. Both leaves preserve x9.
.macro equal
    mov x9, x30
    bl equal_bytes
    mov x30, x9
.endm

.macro memory_routines
copy_bytes:
    cmp C, #64
    b.lo 6f
    // Independent vector accesses handle unaligned RESP payloads.
7:  ldr q0, [B]
    ldr q1, [B, #16]
    ldr q2, [B, #32]
    ldr q3, [B, #48]
    str q0, [A]
    str q1, [A, #16]
    str q2, [A, #32]
    str q3, [A, #48]
    add A, A, #64
    add B, B, #64
    sub C, C, #64
    cmp C, #64
    b.hs 7b
6:
    subs C, C, #16
    b.lo 2f
1:  ldp x7, x8, [B], #16
    stp x7, x8, [A], #16
    subs C, C, #16
    b.hs 1b
2:  tbz C, #3, 5f
    ldr x7, [B], #8
    str x7, [A], #8
5:  ands C, C, #7
    b.eq 4f
3:  ldrb w7, [B], #1
    strb w7, [A], #1
    subs C, C, #1
    b.ne 3b
4:  ret

equal_bytes:
    // Compare complete words, then the remaining zero to seven bytes.
4:  cmp C, #8
    b.lo 3f
    ldr x7, [A], #8
    ldr x8, [B], #8
    cmp x7, x8
    b.ne 2f
    sub C, C, #8
    b 4b
3:  cmp C, #0
    b.eq 2f
1:  ldrb w7, [A], #1
    ldrb w8, [B], #1
    cmp w7, w8
    b.ne 2f
    subs C, C, #1
    b.ne 1b
2:
    ret
.endm
