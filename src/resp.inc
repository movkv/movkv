// RESP2 arrays of bulk strings. [A,B) is always the available input.
// No bytes are overwritten: an incomplete frame can be retried after a read.
parse_frame:
    // The usual GET and SET prefixes encode both lengths in eight bytes.
    // Validate the command terminator before publishing any pointers. Other
    // encodings and fragments still go through the general parser.
    reg C, B
    diff C, A
    cmpi C, 13
    jb parse_array
    load D, A, 0
    num V, 0x0a0d33240a0d322a       // "*2\r\n$3\r\n"
    num F, 2
    cmpr D, V
    je short_command
    plus V, 256                     // "*3\r\n$3\r\n"
    plus F, 1
    cmpr D, V
    jne parse_array
short_command:
    load16 C, A, 11
    cmpi C, 0x0a0d
    jne bad_frame
    store F, M, ARGC
    minus F, 1
    plus A, 8
    store A, M, ARGS
    num V, 3
    store V, M, ARGS+8
    plus A, 5
    offset E, M, ARGS+16
    jmp parse_arg
parse_array:
    read8 C, A
    cmpi C, 42                      // '*'
    jne bad_frame
    plus A, 1
    invoke length_field
    cmpi V, 0
    jle frame_return
    cmpi V, 16
    ja bad_frame
    store V, M, ARGC
    reg F, V
    offset E, M, ARGS
parse_arg:
    cmpr A, B
    jae incomplete
    read8 C, A
    cmpi C, 36                      // '$'
    jne bad_frame
    plus A, 1
    invoke length_field
    cmpi V, 0
    jl frame_return
    store_pair A, V, E, 0
    reg C, B
    diff C, A
    plus V, 2
    cmpr C, V
    jb incomplete
    sum A, V
    load16 D, A, -2
    cmpi D, 0x0a0d
    jne bad_frame
    plus E, 16
    minus F, 1
    if_nonzero F, parse_arg
    reg V, A
    ret
frame_return:
    cmpi V, -2
    je incomplete
bad_frame:
    num V, -1
    ret
incomplete:
    num V, 0
    ret

// Return a nonnegative length or -1 (invalid), -2 (truncated).
// Check after every digit, so multiplication can never overflow.
length_field:
    num V, 0
    reg D, A
length_loop:
    cmpr A, B
    jae short_length
    read8 C, A
    cmpi C, 13
    je length_end
    minus C, 48
    cmpi C, 9
    ja bad_frame
    append_digit V, C
    cmpi V, CAPACITY
    ja bad_frame
    plus A, 1
    jmp length_loop
length_end:
    cmpr A, D
    je bad_frame
    plus A, 1
    cmpr A, B
    jae short_length
    read8 C, A
    cmpi C, 10
    jne bad_frame
    plus A, 1
    ret
short_length:
    num V, -2
    ret

// Format signed V backwards into scratch. Return pointer B and length C.
// Unsigned division also works for the magnitude of INT64_MIN.
format:
    offset B, M, DIGITS_END
    reg E, V
    cmpi V, 0
    jge magnitude
    invert V
magnitude:
    num D, 10
format_loop:
    divide
    plus C, 48
    minus B, 1
    write8 C, B
    if_nonzero V, format_loop
    cmpi E, 0
    jge formatted
    minus B, 1
    put8 45, B
formatted:
    offset C, M, DIGITS_END
    diff C, B
    ret

// Replies accumulate behind the TX_LEFT bytes already waiting in OUTPUT.
.macro reply_tail
    load A, H, TX_LEFT
    sum A, H
    plus A, OUTPUT
.endm
reply_bulk:
    reg P, B
    reg N, C
    reg V, N
    invoke bulk_header
    cmpi N, DIRECT_MIN
    jae direct_bulk
    reg B, P
    reg C, N
    jmp reply_bytes
bulk_header:
    invoke format
    reply_tail
    put8 36, A
    plus A, 1
    copy
    crlf A
    ret

// Include earlier pipelined replies and the new bulk header in vector 0.
// The total forces an immediate flush before another command can run.
direct_bulk:
    offset B, H, OUTPUT
    diff A, B
    store B, M, VECTORS
    store A, M, VECTORS+8
    store P, M, VECTORS+16
    store N, M, VECTORS+24
    sum A, N
    plus A, 2
    store A, H, TX_LEFT
    ret
bulk_end:
    .byte 13, 10
    .balign 4, 0

// Static replies are still copied to a client's private output buffer.
// It may take multiple writable events to flush the response.
.macro fixed name, bytes
\name:
    address B, \bytes
    jmp reply_literal
.endm
fixed reply_ok, str_ok
fixed reply_pong, str_pong
fixed reply_arity, str_arity
fixed reply_protocol, str_protocol
fixed reply_empty, str_empty

reply_literal:
    read8 C, B
    plus B, 1
    reply_tail
reply_bytes:
    copy
    crlf A
    offset V, H, OUTPUT
    diff A, V
    store A, H, TX_LEFT
    ret
