// Resolve the versioned clock_gettime exported by the kernel's ELF64 vDSO.
// Only the kernel-supplied AT_SYSINFO_EHDR is used. Missing metadata, a
// different ABI, or a failed call leaves the ordinary syscall available.
clock_name:
    .byte clock_version - . - 1
#if defined(__aarch64__)
    .asciz "__kernel_clock_gettime"
clock_version:
    .byte clock_strings_end - . - 1
    .asciz "LINUX_2.6.39"
#else
    .asciz "__vdso_clock_gettime"
clock_version:
    .byte clock_strings_end - . - 1
    .asciz "LINUX_2.6"
#endif
clock_strings_end:
.balign 4, 0

// P is the initial stack pointer. Skip argc, argv, NULL, envp and NULL.
resolve_clock:
    load V, P, 0
    lshift V, 3
    sum P, V
    plus P, 16
skip_env:
    load V, P, 0
    plus P, 8
    if_nonzero V, skip_env
find_aux:
    load V, P, 0
    if_zero V, resolve_done
    load S, P, 8
    plus P, 16
    cmpi V, 33                      // AT_SYSINFO_EHDR
    jne find_aux
    if_zero S, resolve_done
    load16 V, S, 18
    cmpi V, machine
    jne resolve_done
    load16 V, S, 54
    cmpi V, 56
    jne resolve_done
    load P, S, 32                   // e_phoff
    sum P, S
    load16 N, S, 56                 // e_phnum
find_dynamic:
    if_zero N, resolve_done
    load32 V, P, 0
    cmpi V, 2                       // PT_DYNAMIC
    je read_dynamic
    plus P, 56
    minus N, 1
    jmp find_dynamic

// The argument area is still zero and unused during startup.
.macro dynamic_ptr tag, offset
    cmpi V, \tag
    jne 1f
    store D, M, ARGS+\offset
    jmp dynamic_next
1:
.endm
read_dynamic:
    load N, P, 32                   // p_filesz
    load P, P, 8                    // p_offset
    sum P, S
dynamic_entry:
    cmpi N, 16
    jb resolve_done
    load V, P, 0
    if_zero V, find_version
    load D, P, 8
    sum D, S                        // both target ABIs use a zero-based vDSO
    dynamic_ptr 4, 0                // DT_HASH
    dynamic_ptr 5, 8                // DT_STRTAB
    dynamic_ptr 6, 16               // DT_SYMTAB
    dynamic_ptr 0x6ffffff0, 24      // DT_VERSYM
    dynamic_ptr 0x6ffffffc, 32      // DT_VERDEF
dynamic_next:
    plus P, 16
    minus N, 16
    jmp dynamic_entry

find_version:
    load E, M, ARGS+8
    load P, M, ARGS+32
    if_zero E, resolve_done
    if_zero P, resolve_done
version_entry:
    load32 A, P, 12                 // vd_aux -> Verdaux.vda_name
    sum A, P
    load32 A, A, 0
    sum A, E
    address B, clock_version
    read8 C, B
    plus B, 1
    equal
    je find_symbol
    load32 V, P, 16                 // vd_next
    if_zero V, resolve_done
    sum P, V
    jmp version_entry

find_symbol:
    load16 D, P, 4                  // vd_ndx
    load_pair P, F, M, ARGS+16
    load N, M, ARGS
    if_zero P, resolve_done
    if_zero F, resolve_done
    if_zero N, resolve_done
    load32 N, N, 4                  // SysV hash nchain = number of symbols
symbol_entry:
    if_zero N, resolve_done
    load16 V, F, 0
    cmpr V, D
    jne symbol_next
    load32 A, P, 0
    sum A, E
    address B, clock_name
    read8 C, B
    plus B, 1
    equal
    jne symbol_next
    load V, P, 8                    // st_value
    if_zero V, resolve_done
    sum V, S
    store V, M, VDSO_CLOCK
    ret
symbol_next:
    plus F, 2
    plus P, 24
    minus N, 1
    jmp symbol_entry
resolve_done:
    ret
