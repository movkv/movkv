// A list is packed like a set, so an element is a name without a value. Elements
// can repeat and keep their places. Pushing shares the editor of the other
// collections, and the remaining commands share their ranges.
list_push_left:
    num V, 1
    jmp list_push
list_push_right:
    num V, 0
list_push:
    store V, M, REVERSED
    num V, LIST
    jmp add_names
// The editor has the list in [P,N). Insert at P, or at the end for RPUSH.
push_entry:
    load V, M, REVERSED
    if_nonzero V, edit_missing
    reg P, N
    jmp edit_missing
// Reply with the new length of the list in slot S.
push_length:
    value_of P, N
    sum N, P
    invoke count_entries
    jmp reply_number

// LPOP key [count] and RPOP key [count].
list_pop_right:
    num V, 1
    jmp list_pop
list_pop_left:
    num V, 0
list_pop:
    load C, M, ARGC
    cmpi C, 3
    ja reply_arity
    num E, LIST
    num F, 0
    jmp pop
// The key of a range is missing. Unlike other ranges, a pop then returns nil, or
// with a count a nil array.
range_missing:
    load V, M, KIND
    cmpi V, LIST
    jne range_empty
    load V, M, ACTION
    cmpi V, 1
    jne range_empty
    load V, M, SCORES
    cmpi V, 3
    je reply_nil
    jmp reply_nil_array

list_range:
    num E, 0
    jmp list_indices
list_trim:
    num E, 4
list_indices:
    num D, LIST
    num F, 0
    jmp range_fixed
// Keep N entries from rank A. E is the index and F its size.
trim_range:
    cmpr N, F
    je reply_ok
    lshift A, 3
    sum A, E
    load V, A, 0
    store V, M, ITEMS
    lshift N, 3
    sum A, N
    load P, A, -8
    invoke pair_size
    sum P, V
    invoke first_key                // keeps P
    value_of A, N
    store A, M, ARGS+32
    load B, M, ITEMS
    reg N, P
    diff N, B
    reg C, N
    copy
    invoke shrink_value
    jmp reply_ok
trim_all:
    invoke first_key
    if_zero V, reply_ok
    invoke remove_key
    jmp reply_ok
