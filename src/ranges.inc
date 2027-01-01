// Whole hashes and sets and the ranges of sorted sets and lists share one reply loop.
set_members:
    num E, 0
    num F, SET
    jmp whole_collection
hash_keys:
    num E, 0
    jmp hash_entries
hash_get_all:
    num E, 1
    jmp hash_entries
hash_values:
    num E, 2
hash_entries:
    num F, HASH
whole_collection:
    arity 2
    store E, M, SCORES
    store F, M, KIND
    num V, 0
    store V, M, RANGE_START
    store V, M, REVERSED
    store V, M, RANGE_MODE
    store V, M, ACTION
    num V, -1
    store V, M, TAKE
    store V, M, RANGE_STOP
    jmp read_range

// A pop takes the first entries of the whole range.
z_pop_max:
    num V, 1
    jmp z_pop
z_pop_min:
    num V, 0
z_pop:
    num E, ZSET
    num F, 1
pop:
    store V, M, REVERSED
    store E, M, KIND
    store F, M, SCORES
    num V, 0
    store V, M, RANGE_START
    store V, M, RANGE_MODE
    num V, -1
    store V, M, RANGE_STOP
    num V, 1
    store V, M, ACTION
    store V, M, TAKE
    load V, M, ARGC
    cmpi V, 2
    jl reply_arity
    je pop_one
    cmpi V, 3
    jne reply_syntax
    invoke count_argument
    if_nonzero C, reply_negative
    jmp read_range
pop_one:
    cmpi E, LIST
    jne read_range
    num V, 3
    store V, M, SCORES
    jmp read_range
// Read the second argument into TAKE. C = 0 on success, 1 if it is not a count.
count_argument:
    load_pair A, B, M, ARGS+32
    invoke integer
    if_nonzero C, count_done
    cmpi V, 0
    jl invalid_number
    store V, M, TAKE
count_done:
    ret

z_count:
    num E, 2
    num F, 1
    jmp range_exact
z_remove_scores:
    num E, 3
    num F, 1
    jmp range_exact
z_remove_ranks:
    num E, 3
    num F, 0
range_exact:
    num D, ZSET
range_fixed:
    arity 4
    num V, 0
    jmp range_begin
z_reverse:
    num V, 1
    jmp range_args
z_range:
    num V, 0
range_args:
    num D, ZSET
    num E, 0
    num F, 0
range_begin:
    store D, M, KIND
    store V, M, REVERSED
    store E, M, ACTION
    store F, M, RANGE_MODE
    num V, 0
    store V, M, SCORES
    store V, M, OFFSET
    store V, M, ARG_POS            // points at LIMIT arguments, if present
    num V, -1
    store V, M, TAKE
    load V, M, ARGC
    cmpi V, 4
    jb reply_arity
    je range_indices
    lshift V, 4
    offset P, M, ARGS
    sum V, P
    reg N, V
    plus P, 64
range_option:
    load_pair A, C, P, 0
    cmpi C, 10
    je try_scores
    load V, M, ARGS+8
    cmpi V, 6
    jne reply_syntax
    cmpi C, 3
    jne try_mode
    lower_word A
    mask V, 0xffffff
    word_is rev
    jne reply_syntax
    num V, 1
    store V, M, REVERSED
    jmp range_advance
try_mode:
    cmpi C, 7
    jne try_limit
    lower_word A
    word_is bysc
    jne reply_syntax
    plus A, 3
    lower_word A
    word_is core
    jne reply_syntax
    num V, 1
    jmp set_mode
try_limit:
    cmpi C, 5
    jne reply_syntax
    lower_word A
    plus A, 1
    word_is byle
    je try_lex
    word_is limi
    jne reply_syntax
    lower_word A
    word_is imit
    jne reply_syntax
    plus P, 16
    store P, M, ARG_POS
    plus P, 16
    cmpr P, N
    jae reply_syntax
    jmp range_advance
try_lex:
    lower_word A
    word_is ylex
    jne reply_syntax
    num V, 2
set_mode:
    load D, M, RANGE_MODE
    if_nonzero D, reply_syntax
    store V, M, RANGE_MODE
    jmp range_advance
try_scores:
    lower_word A
    word_is with
    jne reply_syntax
    plus A, 4
    lower_word A
    word_is scor
    jne reply_syntax
    plus A, 2
    lower_word A
    word_is ores
    jne reply_syntax
    num V, 1
    store V, M, SCORES
range_advance:
    plus P, 16
    cmpr P, N
    jb range_option
range_indices:
    load V, M, RANGE_MODE
    if_nonzero V, range_bounds
    load V, M, ARG_POS
    if_nonzero V, reply_syntax
    load_pair A, B, M, ARGS+32
    invoke integer
    if_nonzero C, reply_integer_error
    store V, M, RANGE_START
    load_pair A, B, M, ARGS+48
    invoke integer
    if_nonzero C, reply_integer_error
    store V, M, RANGE_STOP
    jmp read_range
range_bounds:
    cmpi V, 2
    jne range_limit
    load V, M, SCORES
    if_nonzero V, reply_syntax
range_limit:
    load P, M, ARG_POS
    if_zero P, parse_bounds
    load_pair A, B, P, 0
    invoke integer
    if_nonzero C, reply_integer_error
    store V, M, OFFSET
    load_pair A, B, P, 16
    invoke integer
    if_nonzero C, reply_integer_error
    store V, M, TAKE
parse_bounds:
    offset S, M, LOWER
    load V, M, REVERSED
    lshift V, 4
    offset A, M, ARGS+32
    sum A, V
    invoke parse_bound
    if_zero V, bad_bound
    plus S, 32
    load V, M, REVERSED
    lshift V, 4
    offset A, M, ARGS+48
    diff A, V
    invoke parse_bound
    if_zero V, bad_bound
    load V, M, OFFSET
    store V, M, RANGE_START
    num V, -1
    store V, M, RANGE_STOP
    jmp read_range
bad_bound:
    load V, M, RANGE_MODE
    cmpi V, 1
    je reply_bound
    jmp reply_syntax
range_empty:
    load V, M, ACTION
    cmpi V, 2
    jb empty_collection
    cmpi V, 4
    je trim_all
    num V, 0
    jmp reply_number
empty_collection:
    num V, 0
    jmp range_header
read_range:
    invoke open_collection
    cmpi V, 0
    jl reply_type
    je range_missing
    // Index variable-length entries once for both traversal directions.
    offset F, M, WORK
range_index:
    load V, M, RANGE_MODE
    if_zero V, range_include
    store F, M, ITEM_END
    offset S, M, LOWER
    invoke compare_bound
    cmpi V, 0
    jl range_exclude
    jg above_lower
    load V, S, 24
    if_nonzero V, range_exclude
above_lower:
    plus S, 32
    invoke compare_bound
    cmpi V, 0
    jg range_exclude
    jl below_upper
    load V, S, 24
    if_nonzero V, range_exclude
below_upper:
    load F, M, ITEM_END
    jmp range_include
range_exclude:
    load F, M, ITEM_END
    jmp range_skip
range_include:
    store P, F, 0
    plus F, 8
range_skip:
    invoke pair_size
    sum P, V
    cmpr P, N
    jb range_index
    offset E, M, WORK
    diff F, E
    rshift F, 3                     // cardinality
    load A, M, RANGE_START
    load B, M, RANGE_STOP
    cmpi A, 0
    jge start_ready
    load V, M, RANGE_MODE
    if_nonzero V, range_empty
    sum A, F
    cmpi A, 0
    jge start_ready
    num A, 0
start_ready:
    cmpi B, 0
    jge stop_ready
    sum B, F
stop_ready:
    cmpr A, B
    jg range_empty
    cmpr A, F
    jae range_empty
    cmpr B, F
    jb stop_inside
    reg B, F
    minus B, 1
stop_inside:
    reg N, B
    diff N, A
    plus N, 1
    load C, M, TAKE                 // negative counts are unlimited
    if_zero C, range_empty
    cmpr N, C
    jbe range_action
    reg N, C
    // The range is N entries from rank A. E is the index and F its size.
range_action:
    load V, M, ACTION
    if_zero V, range_list
    cmpi V, 2
    je range_total
    cmpi V, 4
    je trim_range
    // Entries in a range are adjacent. Find the lowest and the highest.
    reg P, A
    load V, M, REVERSED
    if_zero V, range_span
    reg P, F
    diff P, A
    diff P, N
range_span:
    lshift P, 3
    sum P, E
    load V, P, 0
    store V, M, ITEMS
    reg V, N
    lshift V, 3
    sum P, V
    load V, P, -8
    store V, M, ITEM_END
    load V, M, ACTION
    cmpi V, 1
    jne range_remove
    invoke range_list               // copies the entries into the reply
    jmp remove_span
range_remove:
    invoke range_total
    jmp remove_span
range_total:
    reg V, N
    jmp reply_number
range_list:
    load V, M, REVERSED
    if_zero V, range_forward
    minus F, 1
    diff F, A
    reg A, F
range_forward:
    lshift A, 3
    reg P, E
    sum P, A
    load C, M, SCORES
    cmpi C, 3
    je range_entry
    reg V, N
    invoke range_header
range_entry:
    load S, P, 0
    load V, M, SCORES
    cmpi V, 2
    je range_payload
    cmpi V, 4
    jne range_name
    num V, 2
    invoke reply_array
range_name:
    offset B, S, PAIR
    load32 C, S, 0
    invoke array_bulk
    load V, M, SCORES
    if_zero V, range_step
    cmpi V, 3
    je range_step
range_payload:
    payload_of S, B, C
    load V, M, KIND
    cmpi V, ZSET
    je range_score
    invoke array_bulk
    jmp range_step
range_score:
    invoke reply_score
range_step:
    plus P, 8
    load V, M, REVERSED
    if_zero V, range_count
    minus P, 16
range_count:
    minus N, 1
    if_nonzero N, range_entry
    ret

// V counts entries, including zero for an empty or missing collection.
// RESP3 nests each member/score pair except for ZPOP{MIN,MAX} without count.
range_header:
    load D, M, KIND
    cmpi D, SET
    je reply_set
    load C, M, SCORES
    cmpi C, 1
    jne reply_array
    cmpi D, HASH
    je reply_map
    load C, H, PROTO
    cmpi C, 2
    je reply_flat_pairs
    load C, M, ARGC
    cmpi C, 2
    je reply_flat_pairs
    num C, 4
    store C, M, SCORES
    jmp reply_array

// Remove the entries from ITEMS to the one at ITEM_END, inclusive.
remove_span:
    invoke first_key
    load P, M, ITEM_END
    invoke pair_size
    sum P, V
    load A, M, ITEMS
    value_of B, N
    store B, M, ARGS+32
    reg C, B
    sum C, N
    diff C, P                       // bytes after the gap
    diff N, P
    sum N, A
    reg B, P
    copy
// The first N bytes at ARGS 2, inside the record of slot S, are what is left of a
// collection. A smaller value always fits there, so put cannot refuse it.
shrink_value:
    if_zero N, remove_key
    store N, M, ARGS+40
    load V, S, EXPIRY
    store V, M, DEADLINE
    invoke footprint
    invoke put_sized
    jmp mark_kind
// Delete the first argument, which must exist.
remove_key:
    invoke first_key
    invoke release
    changed
    ret

// A points to a range argument. Save the bound at S, using TEMP to
// preserve the first decimal across parsing the second. Return V=0 on error.
parse_bound:
    load_pair B, C, A, 0
    if_zero C, invalid_score
    read8 D, B
    num V, 0
    cmpi D, 40                      // '(' excludes the endpoint
    jne bound_kind
    num V, 1
    plus B, 1
    minus C, 1
bound_kind:
    store V, S, 24
    load E, M, RANGE_MODE
    cmpi E, 2
    je lex_bound
    invoke parse_score
    if_zero V, invalid_score
    store V, S, 0
    store C, S, 16
    offset A, M, LOWER
    cmpr S, A
    jne bound_text
    offset A, M, TEMP
    store A, S, 8
    copy
    ret
lex_bound:
    cmpi V, 1
    je lex_text
    cmpi D, 91                      // '[' includes the endpoint
    jne lex_infinite
    plus B, 1
    minus C, 1
lex_text:
    num V, 0
    store V, S, 0
    store C, S, 16
bound_text:
    store B, S, 8
    num V, 1
    ret
lex_infinite:
    cmpi C, 1
    jne invalid_score
    num V, 1
    cmpi D, 43
    je bound_infinite
    cmpi D, 45
    jne invalid_score
    invert V
bound_infinite:
    store V, S, 0
    ret

compare_bound:
    load V, M, RANGE_MODE
    cmpi V, 2
    je compare_lex_bound
    load V, S, 0
    store V, M, RANK
    load V, S, 8
    store V, M, PAYLOAD
    load V, S, 16
    store V, M, PAYLOAD_LEN
    jmp compare_score
compare_lex_bound:
    load V, S, 0
    invert V
    if_nonzero V, compared
    offset A, P, PAIR
    load32 C, P, 0
    load_pair B, D, S, 8
    jmp lexical
