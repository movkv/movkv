// SPOP key [count]. The other set commands share their code with hashes: a member
// is a field with an empty value.
set_pop:
    num V, -1                       // one member and no array
    store V, M, TAKE
    load V, M, ARGC
    cmpi V, 2
    jl reply_arity
    je set_open
    cmpi V, 3
    jne reply_syntax
    invoke count_argument
    if_nonzero C, reply_negative
set_open:
    num V, SET
    store V, M, KIND
    invoke open_collection
    cmpi V, 0
    jl reply_type
    load C, M, TAKE
    cmpi C, 0
    je set_empty
    jg set_found
    num C, 1
    if_zero V, reply_nil
set_found:
    if_zero V, set_empty
    offset F, M, WORK
    reg S, F
set_index:
    store P, F, 0
    plus F, 8
    invoke pair_size
    sum P, V
    cmpr P, N
    jb set_index
    reg P, S                        // [P,F) are the members to choose from
    reg N, F
    diff N, P
    rshift N, 3
    cmpr N, C
    jbe set_random
    reg N, C
set_random:
    offset S, M, TEMP
    reg E, S
    reg B, N
    lshift B, 3
set_fill:                           // Linux can cut a request over 256 bytes short
    reg A, E
    num C, 0
#ifdef TEST_GETRANDOM
#include "getrandom.inc"
#else
    sc NR_getrandom
#endif
    cmpi V, -4                      // EINTR
    je set_fill
    cmpi V, 0
    jle reply_random                // the set has not changed yet
    sum E, V
    diff B, V
    if_nonzero B, set_fill
    load V, M, TAKE
    cmpi V, 0
    jl set_next
    reg V, N
    invoke reply_set
// Swap a random member to the front, mark it for removal and reply with it. The
// reply must be a copy, because the bytes are about to move.
set_next:
    load V, S, 0
    plus S, 8
    reg D, F
    diff D, P
    rshift D, 3
    divide                          // the remainder in C picks the member
    lshift C, 3
    sum C, P
    load B, C, 0
    load V, P, 0
    store V, C, 0
    plus P, 8
    num V, 1
    store V, B, 8                   // the rank is zero in every other member
    load32 C, B, 0
    plus B, PAIR
    invoke array_bulk
    minus N, 1
    if_nonzero N, set_next

    // Close all the gaps in one pass over the record.
    invoke first_key
    value_of P, N
    sum N, P
    reg F, P
    store P, M, ARGS+32
set_keep:
    invoke pair_size
    load D, P, 8
    if_nonzero D, set_gap
    reg A, F
    reg B, P
    reg C, V
    sum F, V
    sum P, V
    copy
    jmp set_kept
set_gap:
    sum P, V
set_kept:
    cmpr P, N
    jb set_keep
    load V, M, ARGS+32
    diff F, V
    reg N, F
    jmp shrink_value
set_empty:
    num V, 0
    jmp reply_set
