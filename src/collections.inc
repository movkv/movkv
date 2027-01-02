// Collections are packed into a single heap value. Each entry is
// u32 name size, u32 payload size, i64 score rank, then the two byte strings.
// Hashes keep insertion order. Sorted sets keep score and binary member order.
// A command builds changes in WORK and commits them with a single put.

multi_get:
    load N, M, ARGC
    cmpi N, 2
    jb reply_arity
    minus N, 1
    reg V, N
    invoke reply_array
    offset P, M, ARGS+16
multi_next:
    load_pair A, B, P, 0
    invoke lookup
    if_zero V, multi_nil
    slot_kind V
    if_nonzero V, multi_nil
    value_of B, C
    invoke array_bulk
    jmp multi_advance
multi_nil:
    invoke reply_nil
multi_advance:
    plus P, 16
    minus N, 1
    if_nonzero N, multi_next
    ret

// Look up a collection of type KIND. Return -1 for a type mismatch,
// 0 for a miss or 1 with [P,N) pointing to the entries.
open_collection:
    invoke first_key
    if_zero V, collection_return
    slot_kind V
    load C, M, KIND
    cmpr V, C
    jne wrong_collection
    value_of P, N
    sum N, P
    num V, 1
collection_return:
    ret
wrong_collection:
    num V, -1
    ret

// Size of the entry at P, clobbering D and V.
pair_size:
    load32 V, P, 0
    load32 D, P, 4
    sum V, D
    plus V, PAIR
    ret

// Find FIELD in [P,N). On a miss P == N.
find_field:
    load E, M, FIELD
    load F, M, FIELD_LEN
    field_start                     // cache the first word of the search name
field_loop:
    cmpr P, N
    je field_done
    load32 C, P, 0
    cmpr C, F
    jne field_skip
    if_zero C, field_done
    field_compare                   // compare exactly min(C,8) bytes
    jne field_skip
    cmpi C, 8
    jbe field_done
    offset A, P, PAIR+8
    offset B, E, 8
    minus C, 8
    equal
    je field_done
field_skip:
    advance_pair
    jmp field_loop
field_done:
    ret

// Load the address and length of an entry's payload.
.macro payload_of entry, ptr, len
    load32 \ptr, \entry, 0
    sum \ptr, \entry
    plus \ptr, PAIR
    load32 \len, \entry, 4
.endm

// Find the field or member in the second argument in a collection of type E.
// Return -1 for a type mismatch, 0 if the key or the entry is missing, or 1 with
// the key in S, the entry at P and the end of the collection in N.
open_field:
    store E, M, KIND
    invoke open_collection
    cmpi V, 0
    jle collection_return
    load_pair A, B, M, ARGS+32
    store A, M, FIELD
    store B, M, FIELD_LEN
    invoke find_field
    num V, 1
    cmpr P, N
    jne collection_return
    num V, 0
    ret

// V = the number of entries in [P,N).
count_entries:
    num F, 0
count_entry:
    cmpr P, N
    jae entries_counted
    plus F, 1
    advance_pair
    jmp count_entry
entries_counted:
    reg V, F
    ret

z_score:
    num E, ZSET
    jmp get_payload
hash_get:
    num E, HASH
get_payload:
    arity 3
    invoke open_field
    cmpi V, 0
    jl reply_type
    je reply_nil
    payload_of P, B, C
    load V, M, KIND
    cmpi V, ZSET
    je reply_score
    jmp reply_bulk

set_contains:
    num E, SET
    jmp field_exists
hash_exists:
    num E, HASH
field_exists:
    arity 3
    invoke open_field
    cmpi V, 0
    jl reply_type
    jmp reply_number

z_card:
    num E, ZSET
    jmp collection_length
set_card:
    num E, SET
    jmp collection_length
list_length:
    num E, LIST
    jmp collection_length
hash_length:
    num E, HASH
collection_length:
    arity 2
    store E, M, KIND
    invoke open_collection
    cmpi V, 0
    jl reply_type
    je reply_number
    invoke count_entries
    jmp reply_number

// The rank is the number of entries before the member, or after it in reverse.
z_reverse_rank:
    num V, 1
    jmp member_rank
z_rank:
    num V, 0
member_rank:
    store V, M, REVERSED
    arity 3
    num E, ZSET
    invoke open_field
    cmpi V, 0
    jl reply_type
    je reply_nil
    load V, M, REVERSED
    if_nonzero V, rank_after
    reg N, P
    value_of P, C
    invoke count_entries
    jmp reply_number
rank_after:
    invoke count_entries
    minus V, 1                      // the member itself
    jmp reply_number

hash_multi_get:
    load V, M, ARGC
    cmpi V, 3
    jl reply_arity
    num V, HASH
    store V, M, KIND
    invoke open_collection
    cmpi V, 0
    jl reply_type
    jne fields_open
    reg P, N                        // a missing key has no entries
fields_open:
    store P, M, ITEMS
    store N, M, ITEM_END
    load V, M, ARGC
    minus V, 2
    invoke reply_array
    offset D, M, ARGS+32
fields_next:
    store D, M, ARG_POS
    load_pair A, B, D, 0
    store A, M, FIELD
    store B, M, FIELD_LEN
    load P, M, ITEMS
    load N, M, ITEM_END
    invoke find_field
    cmpr P, N
    je fields_nil
    payload_of P, B, C
    invoke array_bulk
    jmp fields_advance
fields_nil:
    invoke reply_nil
fields_advance:
    load D, M, ARG_POS
    plus D, 16
    load V, M, ARGC
    lshift V, 4
    sum V, M
    plus V, ARGS
    cmpr D, V
    jb fields_next
    ret

// Replace the amount with the sum and continue as HSET, except for the reply.
hash_increment:
    arity 4
    load_pair A, B, M, ARGS+48
    invoke integer
    if_nonzero C, reply_integer_error
    store V, M, AMOUNT
    num E, HASH
    invoke open_field
    cmpi V, 0
    jl reply_type
    je hash_sum                     // V is also the value of a missing field
    payload_of P, A, B
    invoke integer
    if_nonzero C, reply_hash_integer
hash_sum:
    load N, M, AMOUNT
    add_checked V, N, reply_overflow
    invoke format
    store_pair B, C, M, ARGS+48
    num V, HASH
    num D, 0
    num F, 1
    jmp edit_start

hash_set_new:
    arity 4
    num E, HASH
    invoke open_field
    cmpi V, 0
    jl reply_type
    je hash_set
    num V, 0
    jmp reply_number
hash_set:
    num V, HASH
    jmp set_pairs
z_add:
    num V, ZSET
set_pairs:
    num D, 0
    jmp edit_pairs
z_increment:
    arity 4
    num V, ZSET
    num D, 0
    num F, 1                        // like ZADD INCR, but without options
    jmp edit_start
set_add:
    num V, SET
add_names:
    load C, M, ARGC
    cmpi C, 3
    jb reply_arity
    num D, 0
    store D, M, PAYLOAD_LEN
    jmp edit_pairs
set_remove:
    num V, SET
    jmp remove_names
hash_delete:
    num V, HASH
    jmp remove_names
z_remove:
    num V, ZSET
remove_names:
    load C, M, ARGC
    cmpi C, 3
    jb reply_arity
    num D, 1
edit_pairs:
    num F, 0
edit_start:
    store F, M, INCREMENTING
    store V, M, KIND
    store D, M, REMOVING
    num E, 0
    store E, M, CONDITION
    store E, M, DIRECTION
    store E, M, COUNT_UPDATES
    store E, M, EDITED
    offset P, M, ARGS
    load N, M, ARGC
    lshift N, 4
    sum N, P
    store N, M, ARG_END
    plus P, 32
    if_nonzero D, edit_begin
    cmpi V, SET                     // or a list
    jae edit_begin
    cmpi V, HASH
    je check_pairs
    if_nonzero F, check_pairs
z_option:
    cmpr P, N
    jae reply_syntax
    load_pair A, C, P, 0
    cmpi C, 4
    jne short_option
    lower_word A
    word_is incr
    jne check_pairs
    num V, 1
    store V, M, INCREMENTING
    jmp option_next
short_option:
    cmpi C, 2
    jne check_pairs
    lower_word A
    mask V, 65535
    word_is ch
    je option_ch
    word_is nx
    je option_nx
    word_is xx
    je option_xx
    word_is gt
    je option_gt
    word_is lt
    jne check_pairs
    num E, 2
    jmp option_direction
option_gt:
    num E, 1
option_direction:
    load V, M, CONDITION
    cmpi V, 1
    je reply_syntax
    load V, M, DIRECTION
    if_zero V, set_direction
    cmpr V, E
    jne reply_syntax
set_direction:
    store E, M, DIRECTION
    jmp option_next
option_nx:
    load V, M, DIRECTION
    if_nonzero V, reply_syntax
    num E, 1
    jmp option_condition
option_xx:
    num E, 2
option_condition:
    load V, M, CONDITION
    if_zero V, set_condition
    cmpr V, E
    jne reply_syntax
set_condition:
    store E, M, CONDITION
    jmp option_next
option_ch:
    num V, 1
    store V, M, COUNT_UPDATES
option_next:
    plus P, 16
    jmp z_option
check_pairs:
    diff N, P
    cmpi N, 32
    jb reply_arity
    je edit_begin
    load V, M, INCREMENTING
    if_nonzero V, reply_syntax
    mask N, 31
    if_nonzero N, reply_arity
edit_begin:
    store P, M, ARG_POS
    load V, M, ARGS+24
    cmpi V, KEY_MAX
    jbe edit_lookup
    if_zero D, reply_limit
    num V, 0
    jmp reply_number
edit_lookup:
    num V, 0
    store V, M, MODIFIED
    store V, M, DEADLINE
    store V, M, RANK
    invoke open_collection
    cmpi V, 0
    jl reply_type
    je edit_empty
    load V, S, EXPIRY
    store V, M, DEADLINE
    reg B, P
    reg C, N
    diff C, P
    offset A, M, WORK
    copy
    jmp edit_ready
edit_empty:
    load D, M, REMOVING
    if_nonzero D, reply_number
    offset A, M, WORK
edit_ready:
    store A, M, ITEM_END
    load D, M, ARG_POS
edit_next:
    load_pair B, C, D, 0
    plus D, 16
    load V, M, REMOVING
    if_nonzero V, edit_field
    load V, M, KIND
    cmpi V, SET
    jae edit_field
    cmpi V, HASH
    je hash_pair
    // ZADD gives the score first, HSET gives the field first.
    store D, M, ARG_POS
    invoke parse_score
    if_zero V, reply_float
    store V, M, RANK
    store B, M, PAYLOAD
    store C, M, PAYLOAD_LEN
    load D, M, ARG_POS
    load_pair B, C, D, 0
    jmp pair_args
hash_pair:
    load_pair A, V, D, 0
    store A, M, PAYLOAD
    store V, M, PAYLOAD_LEN
pair_args:
    plus D, 16
edit_field:
    store D, M, ARG_POS
    store B, M, FIELD
    store C, M, FIELD_LEN
    offset P, M, WORK
    load N, M, ITEM_END
    load V, M, KIND
    cmpi V, LIST
    je push_entry
    invoke find_field
    cmpr P, N
    je edit_missing
    load V, M, REMOVING
    if_nonzero V, erase_field
    load V, M, KIND
    cmpi V, HASH
    je erase_field
    cmpi V, SET
    je edit_advance
    load V, M, CONDITION
    cmpi V, 1
    je edit_advance
    load V, M, INCREMENTING
    if_zero V, check_direction
    store P, M, ARG_SAVED
    invoke add_score
    load P, M, ARG_SAVED
    load N, M, ITEM_END
    if_zero V, reply_float
    store V, M, RANK
    store B, M, PAYLOAD
    store C, M, PAYLOAD_LEN
check_direction:
    invoke compare_score
    cmpi V, 0
    je score_unchanged
    jl score_increases
    load D, M, DIRECTION
    cmpi D, 1
    je edit_advance
    jmp score_changed
score_increases:
    load D, M, DIRECTION
    cmpi D, 2
    je edit_advance
score_changed:
    load V, M, COUNT_UPDATES
    if_zero V, erase_field
    invoke count_change
    jmp erase_field
score_unchanged:
    load V, M, INCREMENTING
    if_zero V, edit_advance
    load V, M, DIRECTION
    if_nonzero V, edit_advance
    jmp incremented_score
erase_field:
    // Close the hole, retaining P for a hash replacement.
    invoke pair_size
    reg A, P
    reg B, P
    sum B, V
    reg C, N
    diff C, B
    diff N, V
    copy
    load V, M, REMOVING
    if_zero V, insert_field
    store N, M, ITEM_END
    invoke count_change
    jmp edit_advance
edit_missing:
    load V, M, REMOVING
    if_nonzero V, edit_advance
    load V, M, CONDITION
    cmpi V, 2
    je edit_advance
    invoke count_change
insert_field:
    num V, 1
    store V, M, EDITED
    load V, M, KIND
    cmpi V, ZSET
    jne insert_here
    offset P, M, WORK
    invoke sorted_position
insert_here:
    load V, M, FIELD_LEN
    load D, M, PAYLOAD_LEN
    sum V, D
    plus V, PAIR
    sum V, N
    offset D, M, WORK+WORK_SIZE
    cmpr V, D
    ja reply_limit
    store V, M, ITEM_END
    // Save the suffix so all copies, including overlapping ones, go forward.
    diff N, P
    offset A, M, TEMP
    reg B, P
    reg C, N
    copy
    load C, M, FIELD_LEN
    store32 C, P, 0
    load D, M, PAYLOAD_LEN
    store32 D, P, 4
    load V, M, RANK
    store V, P, 8
    offset A, P, PAIR
    load B, M, FIELD
    copy
    load B, M, PAYLOAD
    load C, M, PAYLOAD_LEN
    copy
    offset B, M, TEMP
    reg C, N
    copy
edit_advance:
    load D, M, ARG_POS
    load V, M, ARG_END
    cmpr D, V
    jb edit_next
    load V, M, EDITED
    if_nonzero V, commit_pairs
    load V, M, INCREMENTING
    if_nonzero V, reply_nil
    load V, M, MODIFIED
    if_zero V, reply_number
commit_pairs:
    offset B, M, WORK
    load C, M, ITEM_END
    diff C, B
    cmpi C, VALUE_MAX
    ja reply_limit
    if_zero C, remove_collection
    store_pair B, C, M, ARGS+32
    invoke put
    if_zero S, reply_full
    invoke mark_kind
    jmp edit_result
remove_collection:
    invoke remove_key
edit_result:
    load V, M, INCREMENTING
    if_nonzero V, incremented_score
    load V, M, KIND
    cmpi V, LIST
    je push_length
    load V, M, MODIFIED
    jmp reply_number
incremented_score:
    load B, M, PAYLOAD
    load C, M, PAYLOAD_LEN
    load V, M, KIND
    cmpi V, HASH
    je reply_formatted
    jmp reply_score
count_change:
    load V, M, MODIFIED
    plus V, 1
    store V, M, MODIFIED
    ret
mark_kind:
    load V, M, KIND
    lshift V, 24
    load32 C, S, VAL_LEN
    sum V, C
    store32 V, S, VAL_LEN
    ret

// A snapshot is untrusted. Check every boundary before a collection becomes
// visible to the command paths, which can then walk it without rechecking. Sorted
// sets must be in order: removing a range closes one gap from its first entry to
// its last, and would take along any entry that is out of place between them.
// Names that repeat are not looked for, which would mean comparing every pair of
// entries. Only the checksum protects from them.
validate_pairs:
    reg N, P
    load P, M, ARGS+32
    store P, M, ITEMS               // the previous entry, or the first itself
validate_pair:
    reg E, N
    diff E, P
    cmpi E, PAIR
    jb load_failed
    invoke pair_size
    cmpr V, E
    ja load_failed
    load C, M, KIND
    cmpi C, ZSET
    je validate_score
    load D, P, 8
    if_nonzero D, load_failed
    cmpi C, HASH
    je validate_skip
    load32 D, P, 4                  // sets and lists have no values
    if_nonzero D, load_failed
validate_skip:
    sum P, V
    jmp validate_next
validate_score:
    store P, M, ARG_POS
    load32 B, P, 0
    sum B, P
    plus B, PAIR
    load32 C, P, 4
    store B, M, PAYLOAD
    invoke parse_score
    load P, M, ARG_POS
    load N, M, ARGS+48
    if_zero V, load_failed
    load D, P, 8
    cmpr D, V
    jne load_failed
    store D, M, RANK
    load32 D, P, 4
    cmpr D, C
    jne load_failed
    store D, M, PAYLOAD_LEN
    load A, M, PAYLOAD
    equal
    jne load_failed
    load32 V, P, 0
    store V, M, FIELD_LEN
    offset V, P, PAIR
    store V, M, FIELD
    reg N, P
    load P, M, ITEMS
    invoke sorted_position          // as if inserted into the previous entry alone
    cmpr P, N
    jne load_failed
    store P, M, ITEMS
    load N, M, ARGS+48
    advance_pair
validate_next:
    cmpr P, N
    jb validate_pair
    ret
