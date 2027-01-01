// SCAN walks the slot table, which all databases share. A key keeps its slot for life, so a slot number
// is a stable cursor: a full pass returns every key that exists throughout.
.set SCAN_MAX, 1024                 // slots per call, so any reply fits OUTPUT
.set GLOB_MAX, 1024                 // bounds the work of a hostile pattern

scan:
    load V, M, ARGC
    cmpi V, 2
    jl reply_arity
    num V, 0
    store V, M, GLOB
    num V, 10
    store V, M, SCAN_COUNT
    num V, -1
    store V, M, SCAN_KIND
    offset P, M, ARGS+32
scan_option:
    load V, M, ARGC
    scale V, 16
    sum V, M
    plus V, ARGS
    cmpr P, V
    jae scan_cursor
    load_pair A, C, P, 0
    plus P, 32                      // past the name and its value
    cmpr P, V
    ja reply_syntax
    lower_word A
    cmpi C, 4
    je scan_type
    cmpi C, 5
    jne reply_syntax
    plus A, 1
    word_is matc
    je scan_match
    word_is coun
    jne reply_syntax
    lower_word A
    word_is ount
    jne reply_syntax
    load_pair A, B, P, -16
    invoke integer
    if_nonzero C, reply_integer_error
    cmpi V, 1
    jl reply_syntax
    cmpi V, SCAN_MAX
    jbe scan_limit
    num V, SCAN_MAX
scan_limit:
    store V, M, SCAN_COUNT
    jmp scan_option
scan_match:
    lower_word A
    word_is atch
    jne reply_syntax
    load V, P, -16
    store V, M, GLOB
    load V, P, -8
    store V, M, GLOB_LEN
    cmpi V, GLOB_MAX
    ja reply_limit
    jmp scan_option
scan_type:
    word_is type
    jne reply_syntax
    load_pair A, C, P, -16
    num E, LIST+1                   // no key has an unknown type
    lower_word A
    cmpi C, 4
    je scan_collection
    cmpi C, 3
    jne scan_string
    mask V, 0xffffff
    word_is set
    jne scan_kind
    num E, SET
    jmp scan_kind
scan_string:
    cmpi C, 6
    jne scan_kind
    word_is stri
    jne scan_kind
    plus A, 2
    lower_word A
    word_is ring
    jne scan_kind
    num E, 0
    jmp scan_kind
scan_collection:
    word_is hash
    jne scan_zset
    num E, HASH
scan_zset:
    word_is zset
    jne scan_list
    num E, ZSET
scan_list:
    word_is list
    jne scan_kind
    num E, LIST
scan_kind:
    store E, M, SCAN_KIND
    jmp scan_option

scan_cursor:
    load_pair A, B, M, ARGS+16
    invoke integer
    if_nonzero C, reply_integer_error
    cmpi V, KEY_COUNT
    jbe scan_start                  // unsigned, so a negative cursor is the end
    num V, KEY_COUNT
scan_start:
    scale V, ENTRY_SIZE
    sum V, M
    plus V, SLOTS
    store V, M, SLOT_NEXT
    load C, M, SCAN_COUNT
    scale C, ENTRY_SIZE
    sum V, C
    load C, M, FRESH
    cmpr V, C
    jbe scan_end
    reg V, C
scan_end:
    store V, M, SLOT_END
    offset V, M, WORK               // collect slots first, the reply needs a count
    store V, M, FOUND
scan_slot:
    load S, M, SLOT_NEXT
    load V, M, SLOT_END
    cmpr S, V
    jae scan_reply
    offset V, S, ENTRY_SIZE
    store V, M, SLOT_NEXT
    invoke live_slot
    if_zero V, scan_slot
    load E, M, SCAN_KIND
    cmpi E, 0
    jl scan_key
    slot_kind V
    cmpr V, E
    jne scan_slot
scan_key:
    load A, M, GLOB
    if_zero A, scan_found
    load B, M, GLOB_LEN
    sum B, A
    load C, S, DATA
    load D, S, TAG
    mask D, KEY_MASK
    sum D, C
    minus D, 1
    invoke glob
    if_zero V, scan_slot
scan_found:
    load S, M, SLOT_NEXT
    minus S, ENTRY_SIZE
    load V, M, FOUND
    store S, V, 0
    plus V, 8
    store V, M, FOUND
    jmp scan_slot

scan_reply:
    num V, 2
    invoke reply_array
    load V, M, SLOT_NEXT
    load C, M, FRESH
    cmpr V, C
    jb scan_more
    offset V, M, SLOTS
scan_more:
    diff V, M
    minus V, SLOTS
    rshift V, 5                     // ENTRY_SIZE
    invoke format
    reg N, C                        // the bulk header formats over these digits
    offset A, M, TEMP
    copy
    offset B, M, TEMP
    reg C, N
    invoke array_bulk
    offset P, M, WORK
    load N, M, FOUND
    diff N, P
    rshift N, 3
    reg V, N
    invoke reply_array
scan_emit:
    if_zero N, scan_done
    load S, P, 0
    load B, S, DATA
    load C, S, TAG
    mask C, KEY_MASK
    minus C, 1
    invoke array_bulk
    plus P, 8
    minus N, 1
    jmp scan_emit
scan_done:
    ret

// V = 1 if slot S holds a key of the selected database that has not expired.
// Keeps S, P and N.
live_slot:
    load V, S, TAG
    if_zero V, missed
    mask V, DB_MASK
    load E, M, DB
    cmpr V, E
    jne missed
    load V, S, EXPIRY
    if_zero V, found
    invoke clock
    load V, S, EXPIRY
    cmpr V, NOW
    jle missed
    jmp found

// Expired keys can stay in the table for long, so count instead of keeping a total.
db_size:
    arity 1
    num N, 0
    offset S, M, SLOTS
size_slot:
    load V, M, FRESH
    cmpr S, V
    jae size_done
    invoke live_slot
    sum N, V
    plus S, ENTRY_SIZE
    jmp size_slot
size_done:
    reg V, N
    jmp reply_number

// Match the string [C,D) against the Redis glob [A,B). V = 1 for a match.
// Only the last star can need a retry: E is the pattern after it, zero before
// the first one, and F is where its match ends. Clobbers all but M, H and NOW.
glob:
    num E, 0
glob_next:
    cmpr C, D
    jae glob_tail
    cmpr A, B
    jae glob_retry
    read8 V, A
    plus A, 1
    cmpi V, 42                      // '*'
    je glob_star
    cmpi V, 63                      // '?'
    je glob_any
    cmpi V, 91                      // '['
    je glob_class
    cmpi V, 92                      // '\', literal at the end of the pattern
    jne glob_literal
    cmpr A, B
    jae glob_literal
    read8 V, A
    plus A, 1
glob_literal:
    read8 N, C
    cmpr N, V
    jne glob_retry
glob_any:
    plus C, 1
    jmp glob_next
glob_star:
    cmpr A, B
    jae glob_hit
    reg E, A
    reg F, C
    jmp glob_next
glob_retry:
    if_zero E, glob_miss
    plus F, 1
    reg C, F
    reg A, E
    jmp glob_next
glob_tail:
    cmpr A, B
    jae glob_hit
    read8 V, A
    plus A, 1
    cmpi V, 42
    je glob_tail
glob_miss:
    num V, 0
    ret
glob_hit:
    num V, 1
    ret

// P is 1 for a negated class, plus 2 once an item matches. Like Redis, accept
// reversed ranges and let the end of the pattern close the class.
glob_class:
    read8 N, C
    num P, 0
    cmpr A, B
    jae class_done
    read8 V, A
    cmpi V, 94                      // '^'
    jne class_item
    plus A, 1
    num P, 1
class_item:
    cmpr A, B
    jae class_done
    read8 V, A
    plus A, 1
    cmpi V, 93                      // ']'
    je class_done
    cmpi V, 92
    jne class_range
    cmpr A, B
    jae class_single
    read8 V, A
    plus A, 1
    jmp class_single
class_range:
    reg S, B
    diff S, A
    cmpi S, 2
    jb class_single
    read8 S, A
    cmpi S, 45                      // '-'
    jne class_single
    plus A, 1
    read8 S, A
    plus A, 1
    cmpr N, V
    je class_hit
    jb class_below
    cmpr N, S
    jbe class_hit
    jmp class_item
class_below:
    cmpr N, S
    jae class_hit
    jmp class_item
class_single:
    cmpr N, V
    jne class_item
class_hit:
    cmpi P, 1
    ja class_item
    plus P, 2
    jmp class_item
class_done:
    minus P, 1
    cmpi P, 1
    ja glob_retry
    jmp glob_any
