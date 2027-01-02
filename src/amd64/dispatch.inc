.macro fold_ascii
    num D, 0x2020202020202020
    merge V, D
.endm
.macro trim_name length
    .if \length < 8
        lshift V, 64-8*\length
        rshift V, 64-8*\length
    .endif
.endm
.macro compare_name value
    num D, \value
    cmpr V, D
.endm
.macro lower_word ptr
    mov (\ptr), %eax
    or $0x20202020, %eax
.endm

// Replace the first letter with C after computing (first ^ second ^ C) & 31.
// Keep the table base in r11 through jump_command.
.macro command_group
    movzbl %al, %ecx
    sub $97, %ecx
    cmp $25, %ecx
    ja reply_unknown
    mov %eax, %ecx
    shr $8, %ecx
    xor %eax, %ecx
    xor %edx, %ecx
    and $31, %ecx
    mov %dl, %al
    lea command_table(%rip), %r11
    movzwl (%r11,%rcx,2), %esi
    movzwl 2(%r11,%rcx,2), %r9d
    add %r11, B
    add %r11, F
.endm
.macro compare_command_byte
    movzbl (A,D), %ecx
    or $32, %cl
    cmp (B,D), %cl
.endm
.macro jump_command
    movswq (B,C), %rcx
    add %r11, %rcx
    jmp *%rcx
.endm
