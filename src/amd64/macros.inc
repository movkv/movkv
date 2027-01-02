// The first six registers follow Linux's syscall ABI. V is the return value.
#define A %rdi
#define B %rsi
#define C %rdx
#define D %r10
#define E %r8
#define F %r9
#define V %rax
// Keep r12 for the clock. Using it as an address base costs a SIB byte.
#define M %r15
#define H %r13
#define S %r14
#define NOW %r12
#define P %rbx
#define N %rbp
#define INITIAL_SP %rsp
#define VDSO_CLOCK_NAME "__vdso_clock_gettime"
#define VDSO_CLOCK_VERSION "LINUX_2.6"
.set machine, 62
.set NR_mmap, 9
.set NR_socket, 41
.set NR_bind, 49
.set NR_listen, 50
.set NR_accept4, 288
.set NR_read, 0
.set NR_sendto, 44
.set NR_sendmsg, 46
.set NR_setsockopt, 54
.set NR_shutdown, 48
.set NR_close, 3
.set NR_clock, 228
.set NR_epoll_create1, 291
.set NR_epoll_ctl, 233
.set NR_epoll_pwait, 281
.set NR_exit, 60
.set NR_openat, 257
.set NR_faccessat, 269
.set NR_lseek, 8
.set NR_write, 1
.set NR_writev, 20
.set NR_renameat, 264
.set NR_fsync, 74
.set NR_timerfd_create, 283
.set NR_timerfd_settime, 286
.set NR_signalfd4, 289
.set NR_rt_sigprocmask, 14
.set NR_munmap, 11
.set NR_madvise, 28
.set NR_clone, 56
.set NR_wait4, 61
.set NR_getrandom, 318
// Linux packs epoll_event on x86-64.
.set EVENT_DATA, 4
.set EVENT_SIZE, 12

.macro sc nr
    mov $\nr, %eax
    syscall
.endm
// The vDSO uses the SysV ABI. Align a private call frame and preserve
// E/F as well as both arguments for a possible syscall retry.
.macro call_clock
    push N
    push E
    push F
    push A
    push B
    mov %rsp, N
    and $-16, %rsp
    call *V
    mov N, %rsp
    pop B
    pop A
    pop F
    pop E
    pop N
.endm
// Top-level event handlers do not return to a caller.
.macro dispatch name
    call \name
.endm
.macro invoke name
    call \name
.endm
// Writing the low 32 bits also zeroes the upper half. The legacy names
// change prefix (rax -> eax), while the others take a suffix (r8 -> r8d).
.macro with32 op, reg, args:vararg
    .irp suffix, ax,bx,dx,di,si,bp
        .ifc \reg,%r\suffix
            \op %e\suffix, \args
            .set legacy\@, 1
        .endif
    .endr
    .ifndef legacy\@
        \op \reg\()d, \args
    .endif
.endm
.macro immediate dst, value
    .if (\value) == 0
        xor \dst, \dst              // num may clobber flags
    .else
        mov $\value, \dst
    .endif
.endm
.macro num dst, value
    .if (\value) >= 0 && (\value) <= 0xffffffff
        with32 immediate, \dst, \value
    .else
        mov $\value, \dst
    .endif
.endm
.macro reg dst, src
    mov \src, \dst
.endm
.macro address dst, label
    lea \label(%rip), \dst
.endm

.macro offset dst, base, value
    lea \value(\base), \dst
.endm
// As on ARM64, callers must compare explicitly after plus or minus.
.macro plus dst, value
    .if (\value) == 1
        inc \dst
    .else
        add $\value, \dst
    .endif
.endm
.macro minus dst, value
    .if (\value) == 1
        dec \dst
    .else
        sub $\value, \dst
    .endif
.endm
.macro sum dst, src
    add \src, \dst
.endm
.macro diff dst, src
    sub \src, \dst
.endm
// Only the branch is portable. Do not rely on flags after it.
.macro if_zero reg, label
    test \reg, \reg
    je \label
.endm
.macro if_nonzero reg, label
    test \reg, \reg
    jne \label
.endm
.macro cmpi left, value
    .if (\value) == 0
        test \left, \left
    .else
        cmp $\value, \left
    .endif
.endm
.macro cmpr left, right
    cmp \right, \left
.endm
// Append one decimal digit to the accumulator.
.macro append_digit dst, digit
    scale \dst, 10
    sum \dst, \digit
.endm
.macro scale dst, value
    imul $\value, \dst, \dst
.endm

.macro lshift dst, bits
    shl $\bits, \dst
.endm
.macro rshift dst, bits
    shr $\bits, \dst
.endm
.macro mask dst, value
    and $\value, \dst
.endm
// Bitwise or.
.macro merge dst, src
    or \src, \dst
.endm
.macro invert dst
    neg \dst
.endm

.macro add_checked dst, src, overflow
    add \src, \dst
    jo \overflow
.endm
// Unsigned V / D -> V, remainder in C. The caller treats A as scratch.
.macro divide
    xor %edx, %edx
    div %r10
.endm

#include "memory.inc"
#include "hash.inc"
#include "dispatch.inc"
#include "collections.inc"
