// Canonical decimal text gives a stable WITHSCORES reply without libc.
// Rank is the signed count of integer digits. Compare equal ranks by the
// canonical text (reversed for negatives), then by unsigned member bytes.
// Input B,C -> canonical B,C and nonzero rank V. Zero V indicates a bad score.
parse_score:
    if_zero C, invalid_score
    reg A, B
    reg F, A
    sum F, C
    num V, 0
    store V, M, NEGATIVE
    read8 D, A
    cmpi D, 43
    je score_sign
    cmpi D, 45
    jne score_magnitude
    num V, 1
    store V, M, NEGATIVE
score_sign:
    plus A, 1
    minus C, 1
score_magnitude:
    cmpi C, 8
    jne try_inf
    lower_word A
    word_is infi
    jne score_decimal
    plus A, 4
    lower_word A
    word_is nity
    jne invalid_score
    num C, 3
    jmp score_infinite
try_inf:
    cmpi C, 3
    jne score_decimal
    lower_word A
    mask V, 0xffffff
    word_is inf
    jne score_decimal
score_infinite:
    address B, positive_inf
    num V, VALUE_MAX+1
    load D, M, NEGATIVE
    if_zero D, score_done
    minus B, 1
    plus C, 1
    invert V
    ret
score_decimal:
    offset P, M, DECIMAL
    reg N, P
    num E, 0                        // position of the decimal point
score_digit:
    cmpr A, F
    je score_end
    read8 D, A
    plus A, 1
    cmpi D, 46
    je score_dot
    cmpi D, 69
    je score_exponent
    cmpi D, 101
    je score_exponent
    cmpi D, 48
    jb invalid_score
    cmpi D, 57
    ja invalid_score
    write8 D, N
    plus N, 1
    jmp score_digit
score_dot:
    if_nonzero E, invalid_score
    reg E, N
    jmp score_digit
score_exponent:
    cmpr A, F
    je invalid_score
    if_nonzero E, exponent_sign
    reg E, N
exponent_sign:
    num B, 0
    read8 D, A
    cmpi D, 43
    je exponent_skip
    cmpi D, 45
    jne exponent_start
    num B, 1
exponent_skip:
    plus A, 1
    cmpr A, F
    je invalid_score
exponent_start:
    num C, 0
exponent_digit:
    read8 D, A
    minus D, 48
    cmpi D, 9
    ja invalid_score
    append_digit C, D
    cmpi C, 324                     // bound expansion in DECIMAL
    ja invalid_score
    plus A, 1
    cmpr A, F
    jb exponent_digit
    if_zero B, exponent_apply
    invert C
exponent_apply:
    sum E, C
score_end:
    cmpr P, N
    je invalid_score
    if_nonzero E, pad_left
    reg E, N
pad_left:
    cmpr P, E
    jb pad_right
    minus P, 1
    put8 48, P
    jmp pad_left
pad_right:
    cmpr N, E
    jae trim_left
    put8 48, N
    plus N, 1
    jmp pad_right
trim_left:
    reg V, E
    diff V, P
    cmpi V, 1
    je trim_right
    read8 D, P
    cmpi D, 48
    jne trim_right
    plus P, 1
    jmp trim_left
trim_right:
    cmpr N, E
    je score_integer
    reg D, N
    minus D, 1
    read8 C, D
    cmpi C, 48
    jne insert_dot
    minus N, 1
    jmp trim_right
insert_dot:
    reg B, P
    minus P, 1
    reg A, P
    reg C, V
    copy
    put8 46, A
    jmp score_limit
score_integer:
    read8 D, P
    cmpi D, 48
    je score_text                   // normalize negative zero
score_limit:
    // Reject overflow and underflow at the edges of the binary64 range.
    // Only the two boundary decades need a significant-digit comparison.
    cmpi V, 309
    ja invalid_score
    je score_high
    cmpi V, 1
    jne score_negative
    read8 D, P
    cmpi D, 48
    jne score_negative
    offset A, P, 2
    offset B, A, 323
    cmpr N, B
    jbe score_negative
score_leading_zero:
    read8 D, A
    cmpi D, 48
    jne score_negative
    plus A, 1
    cmpr A, B
    jb score_leading_zero
    reg C, N
    diff C, A
    address B, min_significand
    num D, 17
    invoke lexical
    cmpi V, 0
    jl invalid_score
    num V, 1
    jmp score_negative
score_high:
    reg A, P
    address B, max_significand
    num C, 17
    num D, 17
    invoke lexical
    cmpi V, 0
    jg invalid_score
    num V, 309
score_negative:
    load D, M, NEGATIVE
    if_zero D, score_text
    minus P, 1
    put8 45, P
    invert V
score_text:
    reg B, P
    reg C, N
    diff C, P
score_done:
    ret
invalid_score:
    num V, 0
    ret
    .ascii "-"
positive_inf:
    .ascii "inf"
min_significand:
    .ascii "24703282292062327"
max_significand:
    .ascii "17976931348623157"
    .balign 4, 0

// Find the insertion point for the staged member in [P,N).
sorted_position:
    cmpr P, N
    je position_found
    invoke compare_score
    if_nonzero V, position_compare
    offset A, P, PAIR
    load32 C, P, 0
    load B, M, FIELD
    load D, M, FIELD_LEN
    invoke lexical
position_compare:
    cmpi V, 0
    jge position_found
position_next:
    invoke pair_size
    sum P, V
    jmp sorted_position
position_found:
    ret

// Compare the score at P to the staged score.
compare_score:
    load V, P, 8
    load D, M, RANK
    cmpr V, D
    jne rank_difference
    load32 A, P, 0
    sum A, P
    plus A, PAIR
    load32 C, P, 4
    load B, M, PAYLOAD
    load D, M, PAYLOAD_LEN
    invoke lexical
    load D, M, RANK
    cmpi D, 0
    jge compared
    invert V
    ret
rank_difference:
    diff V, D
    ret

// Binary lexicographic comparison of A,C and B,D, including embedded NUL.
lexical:
    if_zero C, compare_length
    if_zero D, compare_length
    read8 V, A
    read8 E, B
    diff V, E
    if_nonzero V, compared
    plus A, 1
    plus B, 1
    minus C, 1
    minus D, 1
    jmp lexical
compare_length:
    reg V, C
    diff V, D
compared:
    ret

// ZADD INCR adds canonical decimal magnitudes one column at a time.
// The larger magnitude supplies the sign. LOWER/UPPER are scratch here,
// storing integer digit count, unsigned text, text length and sign.
add_score:
    offset A, M, LOWER
    load V, P, 8
    load32 B, P, 0
    sum B, P
    plus B, PAIR
    load32 C, P, 4
    invoke operand
    reg E, D
    plus A, 32
    load V, M, RANK
    load B, M, PAYLOAD
    load C, M, PAYLOAD_LEN
    invoke operand
    cmpr D, E
    jbe operands_ready
    reg E, D
operands_ready:
    offset P, M, LOWER
    reg N, A
    load V, P, 0
    load D, N, 0
    cmpr V, D
    ja larger_first
    jb swap_operands
    load_pair A, C, P, 8
    load_pair B, D, N, 8
    reg S, E
    invoke lexical
    reg E, S
    cmpi V, 0
    jge larger_first
swap_operands:
    reg A, P
    reg P, N
    reg N, A
larger_first:
    load V, P, 24
    load D, N, 24
    diff V, D
    store V, M, NEGATIVE            // different signs mean subtraction
    load V, P, 0
    cmpi V, VALUE_MAX+1
    je infinite_sum
    offset S, M, TEMP+WORK_SIZE
    num F, 0                        // carry or borrow
add_column:
    if_nonzero E, column_digits
    minus S, 1
    put8 46, S
column_digits:
    reg A, P
    invoke column_digit
    reg B, V
    sum B, F
    reg A, N
    invoke column_digit
    load D, M, NEGATIVE
    if_zero D, column_sum
    invert V
column_sum:
    sum V, B
    num F, 0
    cmpi V, 0
    jl column_borrow
    cmpi V, 10
    jb column_write
    minus V, 10
    num F, 1
    jmp column_write
column_borrow:
    plus V, 10
    num F, -1
column_write:
    plus V, 48
    minus S, 1
    write8 V, S
    minus E, 1
    load V, P, 0
    sum V, E
    if_nonzero V, add_column
    if_zero F, sum_sign
    minus S, 1
    put8 49, S
sum_sign:
    load V, P, 24
    if_zero V, sum_text
    minus S, 1
    put8 45, S
sum_text:
    reg B, S
    offset C, M, TEMP+WORK_SIZE
    diff C, B
    cmpi C, CAPACITY
    ja invalid_score
    jmp parse_score

infinite_sum:
    load D, N, 0
    cmpr D, V
    jne sum_inf
    load D, M, NEGATIVE
    if_nonzero D, invalid_score
sum_inf:
    load_pair B, C, P, 8
    load D, P, 24
    if_zero D, score_done
    minus B, 1
    plus C, 1
    invert V
    ret

operand:
    num D, 0
    cmpi V, 0
    jge operand_positive
    invert V
    plus B, 1
    minus C, 1
    num D, 1
operand_positive:
    store_pair V, B, A, 0
    store_pair C, D, A, 16
    num D, 0
    cmpr C, V
    jbe operand_done
    reg D, C
    diff D, V
    minus D, 1
operand_done:
    ret

// E is the decimal place, positive right of the point, zero for units.
column_digit:
    load V, A, 0
    sum V, E
    cmpi E, 0
    jg column_index
    minus V, 1
column_index:
    load C, A, 16
    cmpr V, C
    jae column_zero
    load C, A, 8
    sum C, V
    read8 V, C
    minus V, 48
    ret
column_zero:
    num V, 0
    ret
