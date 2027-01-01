// Static PIE with a single executable, read-only segment. All addresses are
// PC-relative, so objcopy can emit .text without a linker or interpreter.
image:
    .byte 0x7f, 'E', 'L', 'F', 2, 1, 1
    .zero 9
    .short 3, machine                       // ET_DYN, e_machine
    .long 1
    .quad start - image, phdr - image
    .quad 0
    .long 0
    .short 64, 56, 1, 0, 0, 0              // one program header, no sections
phdr:
    .long 1, 5                              // PT_LOAD, PF_R | PF_X
    .quad 0, 0, 0
    .quad end - image, end - image, 0
start:
