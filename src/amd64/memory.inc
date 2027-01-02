.macro load dst, base, off
    mov \off(\base), \dst
.endm
.macro store src, base, off
    mov \src, \off(\base)
.endm
// x86 loads in sequence. Both targets require distinct destinations.
.macro load_pair first, second, base, off
    .ifc \first,\base
        .error "first load would overwrite the base"
    .endif
    .ifc \first,\second
        .error "load_pair needs two different destinations"
    .endif
    load \first, \base, \off
    load \second, \base, (\off)+8
.endm
.macro store_pair first, second, base, off
    store \first, \base, \off
    store \second, \base, (\off)+8
.endm
.macro load16 dst, base, off
    movzwq \off(\base), \dst
.endm
.macro load32 dst, base, off
    with32 load, \dst, \base, \off
.endm
.macro store32 src, base, off
    with32 store, \src, \base, \off
.endm
.macro read8 dst, ptr, off=0
    movzbq \off(\ptr), \dst
.endm
.macro write8 src, ptr
    mov \src, %rcx
    mov %cl, (\ptr)
.endm
.macro crlf ptr
    movw $0x0a0d, (\ptr)
    add $2, \ptr
.endm
.macro put8 value, ptr
    movb $\value, (\ptr)
.endm

// Copy C bytes B -> A, advancing both pointers. Only forward overlap is used.
.macro copy
    call copy_bytes
.endm
// Set ZF for equality, including zero length. Advance A and B on a match.
.macro equal
    mov C, %rcx
    test %rcx, %rcx
    repe cmpsb
.endm

.macro memory_routines
copy_bytes:
    mov C, %rcx
    cmp $64, %rcx
    jb 2f
    // Load each entire cache line before writing, even for overlapping moves.
1:  movdqu 0(B), %xmm0
    movdqu 16(B), %xmm1
    movdqu 32(B), %xmm2
    movdqu 48(B), %xmm3
    movdqu %xmm0, 0(A)
    movdqu %xmm1, 16(A)
    movdqu %xmm2, 32(A)
    movdqu %xmm3, 48(A)
    add $64, A
    add $64, B
    sub $64, %rcx
    cmp $64, %rcx
    jae 1b
2:  rep movsb
    ret
.endm
