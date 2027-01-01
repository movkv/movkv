#define A x0
#define B x1
#define C x2
#define D x3
#define E x4
#define F x5
#define V x6
#define M x19
#define H x20
#define S x21
#define NOW x22
#define P x23
#define N x24
#define INITIAL_SP sp
#define jmp b
#define je b.eq
#define jne b.ne
#define jl b.lt
#define jle b.le
#define jg b.gt
#define jge b.ge
#define ja b.hi
#define jae b.hs
#define jb b.lo
#define jbe b.ls
.set machine, 183
.set NR_mmap, 222
.set NR_socket, 198
.set NR_bind, 200
.set NR_listen, 201
.set NR_accept4, 242
.set NR_read, 63
.set NR_sendto, 206
.set NR_sendmsg, 211
.set NR_setsockopt, 208
.set NR_shutdown, 210
.set NR_close, 57
.set NR_clock, 113
.set NR_epoll_create1, 20
.set NR_epoll_ctl, 21
.set NR_epoll_pwait, 22
.set NR_exit, 93
.set NR_openat, 56
.set NR_faccessat, 48
.set NR_lseek, 62
.set NR_write, 64
.set NR_writev, 66
.set NR_renameat, 38
.set NR_fsync, 82
.set NR_timerfd_create, 85
.set NR_timerfd_settime, 86
.set NR_signalfd4, 74
.set NR_rt_sigprocmask, 135
.set NR_munmap, 215
.set NR_madvise, 233
.set NR_clone, 220
.set NR_wait4, 260
.set NR_getrandom, 278
// AArch64 aligns epoll_event.data to an eight-byte boundary.
.set EVENT_DATA, 8
.set EVENT_SIZE, 16

.macro sc nr
    mov x8, #\nr
    svc #0
    mov V, A
.endm
// Preserve the caller's link, E/F and both syscall arguments across AAPCS64.
.macro call_clock
    stp x30, xzr, [sp, #-48]!
    stp E, F, [sp, #16]
    stp A, B, [sp, #32]
    blr V
    mov V, A
    ldp A, B, [sp, #32]
    ldp E, F, [sp, #16]
    ldp x30, xzr, [sp], #48
.endm
// Top-level event handlers do not return to a caller.
.macro dispatch name
    bl \name
.endm
.macro invoke name
    str x30, [sp, #-16]!
    bl \name
    ldr x30, [sp], #16
.endm
.macro num dst, value
    .if (\value) < 0 && (\value) >= -65535
        mov \dst, #(\value)
    .else
        movz \dst, #((\value) & 65535)
        .if ((\value) >> 16) & 65535
            movk \dst, #(((\value) >> 16) & 65535), lsl #16
        .endif
        .if ((\value) >> 32) & 65535
            movk \dst, #(((\value) >> 32) & 65535), lsl #32
        .endif
        .if ((\value) >> 48) & 65535
            movk \dst, #(((\value) >> 48) & 65535), lsl #48
        .endif
    .endif
.endm
.macro reg dst, src
    mov \dst, \src
.endm
.macro address dst, label
    adr \dst, \label
.endm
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
// ADD accepts a 12-bit immediate, optionally shifted left by 12.
.macro offset dst, base, value
    .if (\value) <= 4095 || (((\value) & 4095) == 0 && (\value) < (1<<24))
        add \dst, \base, #(\value)
    .else
        num x7, \value
        add \dst, \base, x7
    .endif
.endm
.macro plus dst, value
    offset \dst, \dst, \value
.endm
.macro minus dst, value
    sub \dst, \dst, #(\value)
.endm
.macro sum dst, src
    add \dst, \dst, \src
.endm
.macro diff dst, src
    sub \dst, \dst, \src
.endm
// Only the branch is portable. Do not rely on flags after it.
.macro if_zero reg, label
    cbz \reg, \label
.endm
.macro if_nonzero reg, label
    cbnz \reg, \label
.endm
.macro cmpi left, value
    .if (\value) < 0
        cmn \left, #(-(\value))
    .elseif (\value) <= 4095
        cmp \left, #(\value)
    .else
        num x7, \value
        cmp \left, x7
    .endif
.endm
.macro cmpr left, right
    cmp \left, \right
.endm
// 10*n + d = d + 2*(n + 4*n), without loading a multiplier.
.macro append_digit dst, digit
    add \dst, \dst, \dst, lsl #2
    add \dst, \digit, \dst, lsl #1
.endm
.macro scale dst, value
    num x7, \value
    mul \dst, \dst, x7
.endm
// FNV-1a on [A, A+C). Keep the prime out of the byte loop.
.macro hash_bytes
    cbz C, 2f
    num x8, 16777619
1:  ldrb w7, [A], #1
    eor V, V, x7
    mul V, V, x8
    subs C, C, #1
    b.ne 1b
2:
.endm
// V = (V ^ the word at \ptr) * D, then V ^= V >> 32.
.macro hash_word ptr
    ldr x7, [\ptr]
    eor V, V, x7
    mul V, V, D
    eor V, V, V, lsr #32
.endm
.macro lshift dst, bits
    lsl \dst, \dst, #(\bits)
.endm
.macro rshift dst, bits
    lsr \dst, \dst, #(\bits)
.endm
.macro mask dst, value
    and \dst, \dst, #(\value)
.endm
// Bitwise or.
.macro merge dst, src
    orr \dst, \dst, \src
.endm
.macro invert dst
    neg \dst, \dst
.endm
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
.macro add_checked dst, src, overflow
    adds \dst, \dst, \src
    b.vs \overflow
.endm
.macro divide
    udiv A, V, D
    msub C, A, D, V
    mov V, A
.endm
// Copy C bytes B -> A, advancing both pointers. Only forward overlap is used.
.macro copy
    mov x9, x30
    bl copy_bytes
    mov x30, x9
.endm
.macro copy_routine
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
.endm
.macro equal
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
.endm
