// Read the clock at most once per readiness event, and only for a command that
// touches an expiration. Clobbers A, B, C, D and V.
clock:
    if_nonzero NOW, clock_ready
    num A, 1                        // CLOCK_MONOTONIC
    invoke read_clock
    reg NOW, V
clock_ready:
    ret

// Read clock A in milliseconds into V. Clobbers A, B, C and D.
read_clock:
    offset B, M, CLOCK
    load V, M, VDSO_CLOCK
    if_zero V, syscall_clock
    call_clock
    if_zero V, clock_ms
syscall_clock:
    sc NR_clock
    cmpi V, 0
    jl fatal
clock_ms:
    load V, M, CLOCK+8
    num D, 1000000
    divide
    load C, M, CLOCK
    scale C, 1000
    sum V, C
    ret

// Lookup A (key), B (length). V = 1 for a match in S, 0 for a miss.
// F points to the link that holds S, or where a missing key belongs.
// E holds the key's tag. This hash is local to the in-memory index.
// P and N survive a lookup so DEL can process multiple keys.
first_key:
    load_pair A, B, M, ARGS+16
lookup:
    cmpi B, KEY_MAX                 // no such key, and its length would not
    ja missed                       // fit the tag
    reg D, A
    reg C, B
    num V, 2166136261
    hash_bytes
    reg E, V
    lshift E, 16
    sum E, B
    plus E, 1
    load C, M, DB
    sum E, C
    reg F, E
    rshift F, 22                    // bucket from hash bits 8 to 23, scaled by 4
    mask F, BUCKET_COUNT*4-4
    sum F, M
    plus F, BUCKETS
walk:
    load32 S, F, 0
    if_zero S, missed
    sum S, M
    load V, S, TAG
    cmpr V, E
    jne next_link
    reg A, D
    load B, S, DATA
    reg C, E
    mask C, KEY_MASK
    minus C, 1
    equal
    jne next_link
    load V, S, EXPIRY
    if_zero V, found
    invoke clock
    load V, S, EXPIRY
    cmpr V, NOW
    jg found
    invoke drop_expired
missed:
    num V, 0
    ret
next_link:
    offset F, S, NEXT
    jmp walk
found:
    num V, 1
    ret

// Release S because its time has come.
drop_expired:
    load V, M, EXPIRED
    plus V, 1
    store V, M, EXPIRED
// Unlink S from the chain at F and return it to the free list. E, F, P and N
// survive.
release:
    invoke retire
    load32 V, S, NEXT
    store32 V, F, 0
    load V, M, FREE
    store32 V, S, NEXT
    reg V, S
    diff V, M
    store V, M, FREE
    num V, 0
    store V, S, TAG                 // snapshots skip unused slots
    ret

// Insert the first argument after a missed lookup, using its E and F.
// S = 0 if the store is full even after dropping expired keys.
install:
    load S, M, FREE
    if_nonzero S, reuse_slot
    load S, M, FRESH
    offset V, M, BUCKETS
    cmpr S, V
    jb fresh_slot
    invoke sweep
    load S, M, FREE
    if_zero S, installed
    invoke first_key                // the sweep may have released F's slot
    load S, M, FREE
reuse_slot:
    sum S, M
    load32 V, S, NEXT
    store V, M, FREE
    jmp link_slot
fresh_slot:
    offset V, S, ENTRY_SIZE
    store V, M, FRESH
link_slot:
    load32 V, F, 0
    store32 V, S, NEXT
    reg V, S
    diff V, M
    store32 V, F, 0
    store E, S, TAG
    num V, 0
    store V, S, DATA                // the caller must assign a value
installed:
    ret

// An earlier deadline may go stale on DEL, PERSIST or overwrite. That costs
// at most one extra sweep. A sweep rebuilds the bound from all surviving keys.
sweep:
    load V, M, NEXT_EXPIRY
    if_zero V, sweep_done
    invoke clock
    load V, M, NEXT_EXPIRY
    cmpr V, NOW
    ja sweep_done
    num E, 0                        // earliest surviving deadline
    offset P, M, BUCKETS
sweep_bucket:
    reg F, P
sweep_link:
    load32 S, F, 0
    if_zero S, sweep_advance
    sum S, M
    load V, S, EXPIRY
    if_zero V, sweep_keep
    cmpr V, NOW
    jg sweep_live
    invoke drop_expired
    jmp sweep_link
sweep_live:
    if_zero E, sweep_earlier
    cmpr V, E
    jae sweep_keep
sweep_earlier:
    reg E, V
sweep_keep:
    offset F, S, NEXT
    jmp sweep_link
sweep_advance:
    plus P, 4
    offset V, M, BUCKETS+BUCKET_COUNT*4
    cmpr P, V
    jb sweep_bucket
    store E, M, NEXT_EXPIRY
sweep_done:
    ret

// Store ARGS 2 under ARGS 1 with the expiration in DEADLINE. S = 0 if full.
put:
    invoke first_key
    num C, 0
    if_zero V, put_sized
    invoke footprint
// Continue with C = bytes that the key uses now, 0 for a key missed by lookup.
// A refused write leaves the old value in place.
put_sized:
    load D, M, ARGS+24
    load V, M, ARGS+40
    sum D, V
    plus D, RECORD_WORD+7
    mask D, -8
    diff D, C
    if_zero D, overwrite            // same aligned size, including INCR
    load V, M, HEAP_LIVE
    sum D, V
    cmpi D, MEMORY_MAX
    ja put_reclaim
    if_nonzero C, assign
    invoke install
    if_nonzero S, assign
    ret
put_reclaim:
    invoke reclaim
    if_nonzero V, put               // expired keys made room, look again
    num S, 0
    ret

// Drop all expired keys if any could be due. V = the bytes that this freed.
reclaim:
    load V, M, HEAP_LIVE
    store V, M, EVENT
    invoke sweep
    load V, M, EVENT
    load C, M, HEAP_LIVE
    diff V, C
    ret

// Pack the first eight lowercase bytes and count the full name at assembly time.
// Options use word_is for 2..4 bytes and name_is for 5..8 bytes.
.macro token text
    .set token_value, 0
    .set token_bits, 0
    .irpc char, \text
        .if token_bits < 64
            .set token_value, token_value | ('\char' << token_bits)
        .endif
        .set token_bits, token_bits + 8
    .endr
.endm
.macro word_is text
    token \text
    cmpi V, token_value
.endm
// CRLF and the output buffer follow the last argument, so the load stays
// in bounds. Both lower_name and name_is may clobber D.
.macro lower_name ptr, length
    load V, \ptr, 0
    fold_ascii
    trim_name \length
.endm
.macro name_is text
    token \text
    compare_name token_value
.endm
.macro arity count
    load V, M, ARGC
    cmpi V, \count
    jne reply_arity
.endm

// For names of 4..16 bytes except PING, bucket by the first two
// folded letters and the length. The length replaces the first letter.
// Given the bucket, length and second letter, the low five bits of
// the first letter identify it uniquely after the a..z check.
.macro tail_bytes text
    .set skip_first, 1
    .irpc ch, \text
        .if !skip_first
            .byte '\ch'
        .endif
        .set skip_first, 0
    .endr
.endm
.macro command text, handler
    token \text
    .if token_bits < 24 || token_bits > 128
        .error "command names must have 3 to 16 letters"
    .elseif token_bits == 24
        .if command_group_no == -1
            cmpi V, token_value
            je \handler
        .endif
    .elseif ((token_value ^ (token_value>>8) ^ (token_bits/8)) & 31) == command_group_no
        .byte token_bits/8
        tail_bytes \text
        .short \handler - command_table
    .endif
.endm
.macro commands group
    .set command_group_no, \group
    command auth, auth
    command client, client
    command config, config
    command dbsize, db_size
    command decr, decrement
    command decrby, decrement_by
    command del, delete_keys
    command exists, exists
    command expire, expire
    command get, get_value
    command getdel, get_delete
    command getex, get_expire
    command hdel, hash_delete
    command hello, hello
    command hexists, hash_exists
    command hget, hash_get
    command hgetall, hash_get_all
    command hincrby, hash_increment
    command hkeys, hash_keys
    command hlen, hash_length
    command hmget, hash_multi_get
    command hset, hash_set
    command hsetnx, hash_set_new
    command hvals, hash_values
    command incr, increment
    command incrby, increment_by
    command info, info
    command llen, list_length
    command lpop, list_pop_left
    command lpush, list_push_left
    command lrange, list_range
    command ltrim, list_trim
    command memory, memory
    command mget, multi_get
    command mset, multi_set
    command persist, persist
    command pexpire, pexpire
    command pttl, pttl
    command quit, quit
    command rpop, list_pop_right
    command rpush, list_push_right
    command sadd, set_add
    command scan, scan
    command scard, set_card
    command select, select
    command set, set_value
    command sismember, set_contains
    command smembers, set_members
    command spop, set_pop
    command srem, set_remove
    command strlen, string_length
    command ttl, ttl
    command type, key_type
    command zadd, z_add
    command zcard, z_card
    command zcount, z_count
    command zincrby, z_increment
    command zpopmax, z_pop_max
    command zpopmin, z_pop_min
    command zrange, z_range
    command zrank, z_rank
    command zrem, z_remove
    command zremrangebyrank, z_remove_ranks
    command zremrangebyscore, z_remove_scores
    command zrevrange, z_reverse
    command zrevrank, z_reverse_rank
    command zscore, z_score
.endm

execute:
    load V, H, LOCKED
    if_nonzero V, locked
    load V, H, CLIENT_DB
    store V, M, DB
    load_pair A, C, M, ARGS
    lower_word A                    // even an empty name is followed by CRLF and buffer space
    cmpi C, 3
    jb reply_unknown
    jne longer_command
    mask V, 0xffffff
    commands -1                     // direct comparisons for three-letter names
    jmp reply_unknown
longer_command:
    cmpi C, 4
    jne long_command
    word_is ping
    je ping
long_command:
    cmpi C, 16
    ja reply_unknown
    command_group                   // [B,F) holds candidates, V is the prefix
command_entry:
    cmpr B, F
    jae reply_unknown
    load32 D, B, 0
    cmpr D, V
    je command_prefix
command_next:
    read8 E, B
    sum B, E
    plus B, 2
    jmp command_entry
command_prefix:
    num D, 4
command_check:
    cmpr D, C
    je command_match
    compare_command_byte
    jne command_next
    plus D, 1
    jmp command_check
command_match:
    jump_command                    // signed offset from command_table
// Adjacent offsets delimit each group, including empty ones.
// Each entry holds a length, the name without its first letter and a handler offset.
#define COMMAND_GROUPS 0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31
command_table:
    .irp id, COMMAND_GROUPS
        .short command_group_\id - command_table
    .endr
    .short command_table_end - command_table
    .irp id, COMMAND_GROUPS
command_group_\id:
        commands \id
    .endr
#undef COMMAND_GROUPS
command_table_end:
    .balign 4, 0

// Log the name too, so the container's log shows what a client is missing.
// Clients choose these bytes: cut long names and mask anything that could
// forge a line or control a terminal.
.set LOG_NAME_MAX, 32
unknown_subcommand:
    num F, 2                        // words to log
    jmp log_unknown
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
unknown_unlogged:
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

select:
    arity 2
    load_pair A, B, M, ARGS+16
    invoke integer
    if_nonzero C, reply_integer_error
    cmpi V, DB_COUNT
    jae reply_integer_error
    lshift V, DB_SHIFT
    store V, H, CLIENT_DB
    jmp reply_ok

// Libraries introduce themselves on connect. Nothing here lists clients, so
// accept the details and drop them.
client:
    load V, M, ARGC
    cmpi V, 2
    jl reply_arity
    load_pair A, C, M, ARGS+16
    cmpi C, 7
    jne client_probe
    lower_name A, 7
    name_is setinfo
    je client_info
    name_is setname
    jne unknown_subcommand
    arity 3
    jmp reply_ok
client_info:
    arity 4
    jmp reply_ok

// Clients probe for MAINT_NOTIFICATIONS on connect. Keep the error so they
// can disable notifications, but leave the probe out of the server log.
client_probe:
    cmpi C, 19
    jne unknown_subcommand
    address B, str_maint_notifications
    num E, 32
client_letter:
    read8 V, A
    read8 D, B
    cmpr V, D
    je client_next                  // match '_' before folding ASCII letters
    merge V, E
    cmpr V, D
    jne unknown_subcommand
client_next:
    plus A, 1
    plus B, 1
    minus C, 1
    if_nonzero C, client_letter
    jmp unknown_unlogged

// CONFIG GET knows one parameter, by its name or as part of "*".
config:
    load N, M, ARGC
    cmpi N, 2
    jl reply_arity
    load_pair A, C, M, ARGS+16
    cmpi C, 3
    jne unknown_subcommand
    lower_word A
    mask V, 0xffffff
    word_is get
    jne unknown_subcommand
    minus N, 2
    if_zero N, reply_arity
    offset P, M, ARGS+16
config_parameter:
    plus P, 16
    load_pair A, C, P, 0
    cmpi C, 1
    jne config_name
    read8 V, A
    cmpi V, 42                      // '*'
    je config_databases
config_name:
    cmpi C, 9
    jne config_next
    lower_word A
    word_is data
    jne config_next
    plus A, 4
    lower_word A
    word_is base
    jne config_next
    plus A, 1
    lower_word A
    word_is ases
    je config_databases
config_next:
    minus N, 1
    if_nonzero N, config_parameter
    num V, 0
    jmp reply_map
config_databases:
    num V, 1
    invoke reply_map
    address B, str_databases
    jmp reply_literal

// Look up the first argument. Jump to missing with V = 0 if there is no such key
// and reply with an error if it is not a string.
.macro string_key missing
    invoke first_key
    if_zero V, \missing
    slot_kind V
    if_nonzero V, reply_type
.endm

get_value:
    arity 2
    string_key reply_nil
get_reply:
    value_of B, C
    jmp reply_bulk

string_length:
    arity 2
    string_key reply_number
    value_length V
    jmp reply_number

// A released record keeps its bytes until the next command, and by then
// reply_bulk has sent or copied them.
get_delete:
    arity 2
    string_key reply_nil
    value_of P, N
    invoke release
    changed
    reg B, P
    reg C, N
    jmp reply_bulk

// Like Redis, a missing key hides an invalid TTL but not a syntax error.
get_expire:
    load V, M, ARGC
    cmpi V, 2
    jl reply_arity
    offset B, M, ARGS+32
    invoke string_options
    merge C, E                      // the other options belong to SET
    merge C, F
    if_nonzero C, reply_syntax
    string_key reply_nil
    if_zero N, get_reply
    invoke option_deadline
    cmpi C, 1
    je reply_integer_error
    ja reply_bad_getex
    load D, M, DEADLINE
    invoke set_expiry
    jmp get_reply

key_type:
    arity 2
    invoke first_key
    address B, str_none
    if_zero V, reply_literal
    slot_kind V
    address B, str_string
    cmpi V, HASH
    jb reply_literal
    address B, str_hash
    je reply_literal
    address B, str_zset
    cmpi V, ZSET
    je reply_literal
    address B, str_set
    cmpi V, SET
    je reply_literal
    address B, str_list
    jmp reply_literal

// Convert a positive duration V into a monotonic deadline. N is 1000
// for seconds or 1 for milliseconds. Keep room for TTL rounding.
deadline:
    reg E, V
    invoke clock
    reg V, E
    cmpi N, 1
    je duration_ms
    num D, 9223372036854775
    cmpr V, D
    ja invalid_number
    scale V, 1000
duration_ms:
    num D, 9223372036854775307
    diff D, NOW
    cmpr V, D
    ja invalid_number
    sum V, NOW
    store V, M, DEADLINE
    num C, 0
    ret

// Turn the TTL argument at P, in units of N, into DEADLINE. C = 0 on success,
// 1 if it is not an integer, 2 if it is out of range.
option_deadline:
    load_pair A, B, P, 0
    invoke integer
    if_nonzero C, ttl_done
    cmpi V, 0
    jle ttl_invalid
    invoke deadline
    if_zero C, ttl_done
ttl_invalid:
    num C, 2
ttl_done:
    ret

// Read the options of SET and GETEX from B to the last argument. C = 0 on success.
// E is 1 for NX or 2 for XX, and F is 1 for KEEPTTL. N is the unit of the TTL
// argument at P in milliseconds, 0 without one. P and N survive a lookup.
string_options:
    num E, 0
    num F, 0
    num N, 0
    load S, M, ARGC
    lshift S, 4
    sum S, M
    plus S, ARGS
string_option:
    num C, 0
    cmpr B, S
    jae ttl_done
    load_pair A, C, B, 0
    plus B, 16
    cmpi C, 2
    je string_flag
    cmpi C, 7
    jne invalid_number
    lower_name A, 7
    name_is keepttl
    jne invalid_number
    if_nonzero N, invalid_number
    num F, 1
    jmp string_option
string_flag:
    lower_word A
    mask V, 65535
    num D, 1                        // NX, or PX in milliseconds
    word_is nx
    je string_condition
    word_is px
    je string_ttl
    num D, 2
    word_is xx
    je string_condition
    num D, 1000
    word_is ex
    jne invalid_number
string_ttl:
    if_nonzero F, invalid_number
    if_zero N, string_unit
    cmpr N, D
    jne invalid_number
string_unit:
    reg N, D
    cmpr B, S
    jae invalid_number
    reg P, B
    plus B, 16
    jmp string_option
string_condition:
    if_zero E, condition_set
    cmpr E, D
    jne invalid_number
condition_set:
    reg E, D
    jmp string_option

set_value:
    load C, M, ARGC
    cmpi C, 3
    jl reply_arity
    load V, M, ARGS+24
    cmpi V, KEY_MAX
    ja reply_limit
    load V, M, ARGS+40
    cmpi V, VALUE_MAX
    ja reply_limit
    num V, 0
    store V, M, DEADLINE
    cmpi C, 3
    jne set_options
    invoke put
set_reply:
    if_zero S, reply_full
    jmp reply_ok
set_options:
    offset B, M, ARGS+48
    invoke string_options
    if_nonzero C, reply_syntax
    store E, M, CONDITION
    store F, M, KEEP_TTL
    if_zero N, set_lookup
    invoke option_deadline
    cmpi C, 1
    je reply_integer_error
    ja reply_bad_ttl
set_lookup:
    invoke first_key
    load D, M, CONDITION
    if_zero V, set_missing
    cmpi D, 1
    je reply_nil
    load V, M, KEEP_TTL
    if_zero V, set_replace
    load V, S, EXPIRY
    store V, M, DEADLINE
set_replace:
    invoke footprint
    jmp set_sized
set_missing:
    cmpi D, 2
    je reply_nil
    num C, 0
set_sized:
    invoke put_sized
    jmp set_reply

// MSET writes all pairs or none, so first check the limits and the room for all
// of them. Only the last value of a repeated key counts.
multi_set:
    load V, M, ARGC
    cmpi V, 3
    jl reply_arity
    reg C, V
    mask C, 1
    if_zero C, reply_arity
    lshift V, 4
    sum V, M
    plus V, ARGS
    store V, M, ARG_END
mset_measure:
    num N, 0                        // bytes that the store will grow by
    store N, M, NEW_KEYS
    offset P, M, ARGS+16
mset_size:
    load B, P, 8
    cmpi B, KEY_MAX
    ja reply_limit
    load V, P, 24
    cmpi V, VALUE_MAX
    ja reply_limit
    invoke set_again
    if_nonzero V, mset_sized
    load_pair A, B, P, 0
    invoke lookup
    if_zero V, mset_new
    invoke footprint
    diff N, C
    jmp mset_grow
mset_new:
    load V, M, NEW_KEYS
    plus V, 1
    store V, M, NEW_KEYS
mset_grow:
    load V, P, 8
    load D, P, 24
    sum V, D
    plus V, RECORD_WORD+7
    mask V, -8
    sum N, V
mset_sized:
    plus P, 32
    load V, M, ARG_END
    cmpr P, V
    jb mset_size

    load V, M, HEAP_LIVE
    sum V, N
    cmpi V, MEMORY_MAX
    ja mset_reclaim
    reg V, M                        // slots that were never used
    plus V, BUCKETS
    load C, M, FRESH
    diff V, C
    rshift V, 5                     // ENTRY_SIZE
    load D, M, NEW_KEYS
    load S, M, FREE
mset_slot:
    cmpr V, D
    jae mset_write
    if_zero S, mset_reclaim
    sum S, M
    load32 S, S, NEXT
    plus V, 1
    jmp mset_slot
mset_reclaim:
    invoke reclaim
    if_nonzero V, mset_measure
    jmp reply_full

// From here on nothing can fail. The live data may pass its limit until a later
// pair shrinks, which the slack at the end of the heap absorbs.
mset_write:
    num V, 0
    store V, M, DEADLINE
    offset P, M, ARGS+16
mset_pair:
    invoke set_again
    if_nonzero V, mset_next
    load_pair A, B, P, 0            // assign takes the first two arguments
    load_pair C, D, P, 16
    store_pair A, B, M, ARGS+16
    store_pair C, D, M, ARGS+32
    store P, M, ARG_POS
    invoke lookup
    if_nonzero V, mset_assign
    invoke install
mset_assign:
    invoke assign
    load P, M, ARG_POS
mset_next:
    plus P, 32
    load V, M, ARG_END
    cmpr P, V
    jb mset_pair
    jmp reply_ok

// V = 1 if a later pair sets the key of the pair at P again. Keeps P and N.
set_again:
    reg F, P
set_later:
    plus F, 32
    load V, M, ARG_END
    cmpr F, V
    jae missed
    load C, P, 8
    load V, F, 8
    cmpr C, V
    jne set_later
    load A, P, 0
    load B, F, 0
    equal
    jne set_later
    jmp found

// Count the keys that exist, and for DEL remove them. A repeated key counts
// again for EXISTS.
exists:
    num V, 0
    jmp count_keys
delete_keys:
    num V, 1
count_keys:
    store V, M, REMOVING
    load V, M, ARGC
    cmpi V, 2
    jl reply_arity
    offset P, M, ARGS+16
    num N, 0
delete_next:
    load_pair A, B, P, 0
    invoke lookup
    if_zero V, delete_advance
    plus N, 1
    load V, M, REMOVING
    if_zero V, delete_advance
    invoke release
    changed
delete_advance:
    plus P, 16
    load V, M, ARGC
    scale V, 16
    sum V, M
    plus V, ARGS
    cmpr P, V
    jb delete_next
    reg V, N
    jmp reply_number

// Counters. N is the amount to add.
increment_by:
    num P, 0
    jmp read_amount
decrement_by:
    num P, 1
read_amount:
    arity 3
    load_pair A, B, M, ARGS+32
    invoke integer
    if_nonzero C, reply_integer_error
    reg N, V
    if_zero P, add_amount
    num D, 1<<63                    // INT64_MIN has no positive counterpart
    cmpr V, D
    je reply_overflow
    invert N
    jmp add_amount
decrement:
    num N, -1
    jmp add_one
increment:
    num N, 1
add_one:
    arity 2
add_amount:
    load V, M, ARGS+24
    cmpi V, KEY_MAX
    ja reply_limit
    num V, 0
    store V, M, DEADLINE
    string_key add_missing
    load V, S, EXPIRY
    store V, M, DEADLINE
    value_of A, B
    invoke integer
    if_nonzero C, reply_integer_error
    add_checked V, N, reply_overflow
    invoke format
    store_pair B, C, M, ARGS+32
    invoke footprint
    invoke put_sized
    jmp add_reply
add_missing:
    reg V, N
    invoke format
    store_pair B, C, M, ARGS+32
    invoke put                      // format clobbered the lookup's result
add_reply:
    if_zero S, reply_full
    load B, M, ARGS+32              // reuse the decimal bytes just stored
    load C, M, ARGS+40
    jmp reply_formatted

pexpire:
    num N, 1
    jmp expire_in
expire:
    num N, 1000
expire_in:
    arity 3
    load_pair A, B, M, ARGS+32
    invoke integer
    if_nonzero C, reply_integer_error
    cmpi V, 0
    jle expire_now
    invoke deadline
    if_nonzero C, reply_integer_error
    invoke first_key
    if_zero V, reply_number
    load D, M, DEADLINE
    invoke set_expiry
    jmp reply_number
expire_now:
    invoke first_key
    if_zero V, reply_number
    invoke release
    changed
    jmp reply_number
persist:
    arity 2
    invoke first_key
    if_zero V, reply_number
    load V, S, EXPIRY
    if_zero V, reply_number
    num D, 0
    store D, S, EXPIRY
    changed
    jmp reply_number
ttl:
    num N, 1000
    jmp remaining
pttl:
    num N, 1
remaining:
    arity 2
    invoke first_key
    if_zero V, missing_ttl
    load V, S, EXPIRY
    if_zero V, no_expiry
    diff V, NOW
    cmpi N, 1
    je reply_number
    plus V, 500
    num D, 1000
    divide
    jmp reply_number
missing_ttl:
    num V, -2
    jmp reply_number
no_expiry:
    num V, -1
    jmp reply_number
