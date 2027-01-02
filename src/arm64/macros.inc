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
#define VDSO_CLOCK_NAME "__kernel_clock_gettime"
#define VDSO_CLOCK_VERSION "LINUX_2.6.39"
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
    .if (\value) >= -65535 && (\value) <= 65535
        mov \dst, #(\value)
    .elseif ((\value) >> 32) != 0
        ldr \dst, =(\value)
    .elseif ((\value) & 65535) == 0
        movz \dst, #(((\value) >> 16) & 65535), lsl #16
    .else
        movz \dst, #((\value) & 65535)
        movk \dst, #(((\value) >> 16) & 65535), lsl #16
    .endif
.endm
.macro reg dst, src
    mov \dst, \src
.endm
.macro address dst, label
    adr \dst, \label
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
    .elseif (\value) <= 4095 || (((\value) & 4095) == 0 && (\value) < (1<<24))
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

.macro add_checked dst, src, overflow
    adds \dst, \dst, \src
    b.vs \overflow
.endm
.macro divide
    udiv A, V, D
    msub C, A, D, V
    mov V, A
.endm

#include "memory.inc"
#include "hash.inc"
#include "dispatch.inc"
#include "collections.inc"
