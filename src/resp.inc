// Both RESP versions send commands as arrays of bulk strings. [A,B) is the available input.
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

// Parse a canonical signed 64-bit decimal from A, length B. Return V,
// C = 0 on success. No whitespace, plus sign, leading zeroes or negative zero.
integer:
    num V, 0
    num F, 0
    if_zero B, invalid_number
    read8 D, A
    cmpi D, 45
    jne first_digit
    num F, 1
    plus A, 1
    minus B, 1
    if_zero B, invalid_number
    read8 D, A
first_digit:
    cmpi D, 48
    jne nonzero
    sum B, F
    cmpi B, 1
    jne invalid_number
    num C, 0
    ret
nonzero:
    num E, 922337203685477580
digit_loop:
    read8 D, A
    minus D, 48
    cmpi D, 9
    ja invalid_number
    cmpr V, E
    ja invalid_number
    jb digit_ok
    offset C, F, 7                  // last digit <= 7 or 8 for INT64_MIN
    cmpr D, C
    ja invalid_number
digit_ok:
    append_digit V, D
    plus A, 1
    minus B, 1
    if_nonzero B, digit_loop
    if_zero F, positive
    invert V
positive:
    num C, 0
    ret
invalid_number:
    num C, 1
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
reply_number:
    invoke format
reply_formatted:
    reply_tail
    put8 58, A                      // ':'
    plus A, 1
    jmp reply_bytes
// Maps and sets flatten to arrays in RESP2. V counts pairs for a map.
.macro aggregate marker
    invoke format
    reply_tail
    put8 \marker, A
    plus A, 1
    jmp reply_bytes
.endm
reply_map:
    load C, H, PROTO
    cmpi C, 2
    je reply_flat_pairs
    aggregate 37                    // '%'
reply_flat_pairs:
    lshift V, 1
    jmp reply_array
reply_set:
    load C, H, PROTO
    cmpi C, 2
    je reply_array
    aggregate 126                   // '~'
reply_array:
    aggregate 42                    // '*'

// Scores already contain canonical decimal text. A range can include many
// scores, so buffer each one just like the member preceding it.
reply_score:
    load V, H, PROTO
    cmpi V, 2
    je array_bulk
    reply_tail
    put8 44, A                      // ','
    plus A, 1
    jmp reply_bytes

// INFO is a verbatim string in RESP3. The four-byte format tag counts
// towards the length, but is separate from the text at B.
reply_text:
    load V, H, PROTO
    cmpi V, 2
    je reply_bulk
    reg P, B
    reg N, C
    offset V, N, 4
    invoke format
    reply_tail
    put8 61, A                      // '='
    plus A, 1
    copy
    crlf A
    num V, 0x3a747874               // "txt:"
    store32 V, A, 0
    plus A, 4
    jmp buffered_bulk

// Array elements must be buffered even when large. Preserve P/N for loops.
array_bulk:
    store B, M, BULK_PTR
    store C, M, BULK_LEN
    reg V, C
    invoke bulk_header
    load B, M, BULK_PTR
    load C, M, BULK_LEN
    jmp reply_bytes
reply_bulk:
    reg P, B
    reg N, C
    reg V, N
    invoke bulk_header
    cmpi N, DIRECT_MIN
    jae direct_bulk
buffered_bulk:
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
fixed reply_integer_error, str_integer
fixed reply_hash_integer, str_hash_integer
fixed reply_overflow, str_overflow
fixed reply_protocol, str_protocol
fixed reply_limit, str_limit
fixed reply_full, str_full
fixed reply_syntax, str_syntax
fixed reply_bad_ttl, str_ttl
fixed reply_bad_getex, str_ttl_getex
fixed reply_type, str_type
fixed reply_float, str_float
fixed reply_bound, str_bound
fixed reply_negative, str_negative
fixed reply_random, str_random
fixed reply_locked, str_locked
fixed reply_denied, str_denied_login
fixed reply_no_password, str_not_needed
fixed reply_bad_version, str_bad_version
fixed reply_no_proto, str_no_proto

reply_nil_array:
    address B, str_nil_array
    jmp reply_null
reply_nil:
    address B, str_nil
reply_null:
    load V, H, PROTO
    cmpi V, 2
    je reply_literal
    address B, str_null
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
