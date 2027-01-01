// Pack a lowercase token in little-endian order at assembly time. Use
// word_is for the low 2..4 bytes.
.macro token text
    .set token_value, 0
    .set token_bits, 0
    .irpc char, \text
        .set token_value, token_value | ('\char' << token_bits)
        .set token_bits, token_bits + 8
    .endr
.endm
.macro word_is text
    token \text
    cmpi V, token_value
.endm
.macro arity count
    load V, M, ARGC
    cmpi V, \count
    jne reply_arity
.endm

execute:
    load_pair A, C, M, ARGS
    lower_word A                    // even an empty name is followed by CRLF and buffer space
    cmpi C, 4
    jne reply_unknown
    word_is ping
    je ping
    word_is quit
    je quit
    jmp reply_unknown

// Log the name too, so the container's log shows what a client is missing.
// Clients choose these bytes: cut long names and mask anything that could
// forge a line or control a terminal.
.set LOG_NAME_MAX, 32
reply_unknown:
    num F, 1
log_unknown:
    offset A, M, TEMP
    address B, str_log_unknown
    read8 C, B
    plus B, 1
    copy
    offset P, M, ARGS
log_word:
    load_pair B, N, P, 0
    cmpi N, LOG_NAME_MAX
    jbe log_name
    num N, LOG_NAME_MAX
log_name:
    sum N, B
log_byte:
    cmpr B, N
    jae log_next
    read8 V, B
    plus B, 1
    reg C, V
    minus C, 32
    cmpi C, 94                      // printable ASCII is 32 to 126
    jbe log_printable
    num V, 63                       // '?'
log_printable:
    write8 V, A
    plus A, 1
    jmp log_byte
log_next:
    minus F, 1
    if_zero F, log_line
    put8 32, A
    plus A, 1
    plus P, 16
    jmp log_word
log_line:
    put8 10, A
    plus A, 1
    offset B, M, TEMP
    reg C, A
    diff C, B
    num A, 2
    sc NR_write
    address B, str_unknown
    jmp reply_literal

ping:
    load V, M, ARGC
    cmpi V, 1
    je reply_pong
    cmpi V, 2
    jne reply_arity
    load_pair B, C, M, ARGS+16
    jmp reply_bulk
quit:
    arity 1
    num V, 1
    store V, H, CLOSING
    jmp reply_ok
