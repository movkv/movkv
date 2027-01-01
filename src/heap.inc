// Keys and values are packed into records in allocation order. A record starts
// with its size << 32 and the offset of its slot, or 0 once it is dead. Keys
// that change size leave dead records behind until the heap is compacted.

// Mark the store as changed since the last snapshot. Clobbers V.
.macro changed
    num V, 1
    store V, M, DIRTY
.endm

.macro value_length dst
    load32 \dst, S, VAL_LEN
    mask \dst, 0xffffff
.endm
.macro slot_kind dst
    read8 \dst, S, VAL_LEN+3        // high byte, little-endian on both targets
.endm

// Return in C the bytes that slot S needs in the heap. Clobbers D.
footprint:
    load C, S, TAG
    mask C, KEY_MASK                // key length + 1
    value_length D
    sum C, D
    plus C, RECORD_WORD-1+7
    mask C, -8
    ret

// Load the address and length of slot S's value.
.macro value_of ptr, len
    load \ptr, S, DATA
    load \len, S, TAG
    mask \len, KEY_MASK
    sum \ptr, \len
    minus \ptr, 1
    value_length \len
.endm

// Mark the record of slot S as dead. Clobbers A, C, D and V.
retire:
    invoke footprint
    load V, M, HEAP_LIVE
    diff V, C
    store V, M, HEAP_LIVE
    load A, S, DATA
    load V, A, -RECORD_WORD
    rshift V, 32
    lshift V, 32
    store V, A, -RECORD_WORD
    ret

// The key and aligned footprint are unchanged. Keep the record and counters.
overwrite:
    load A, S, DATA
    load C, M, ARGS+24
    sum A, C
    load V, M, ARGS+40
    store32 V, S, VAL_LEN
    jmp assign_value

// Set slot S to the value in ARGS 2 and the expiration in DEADLINE. ARGS 1 is
// the key. DATA = 0 marks a slot without a record. Clobbers all but S and H.
assign:
    load A, S, DATA
    if_zero A, assign_length
    load V, A, -RECORD_WORD
    rshift V, 32
    reg F, V                        // room in the current record
    invoke retire
assign_length:
    load V, M, ARGS+40
    store32 V, S, VAL_LEN
    invoke footprint
    load A, S, DATA
    if_zero A, allocate
    cmpr C, F
    ja allocate
    minus A, RECORD_WORD            // fits, revive the record
    reg V, F
    lshift V, 32
    jmp own_record
allocate:
    load V, M, HEAP_USED
    sum V, C
    num D, HEAP_SIZE
    cmpr V, D
    jbe append_record
    // Under heavy write pressure finish the pending pass synchronously.
    // A second pass may be needed for holes made behind the scan cursor.
    num V, HEAP_SIZE
    invoke compact
    invoke footprint
    jmp allocate
append_record:
    load A, M, HEAP_USED
    store V, M, HEAP_USED
    sum A, M
    plus A, HEAP
    reg V, C
    lshift V, 32
own_record:
    sum V, S
    diff V, M
    store V, A, 0
    load V, M, HEAP_LIVE
    sum V, C
    store V, M, HEAP_LIVE
    plus A, RECORD_WORD
    store A, S, DATA
    load_pair B, C, M, ARGS+16
    copy
assign_value:
    load_pair B, C, M, ARGS+32
    copy
    load D, M, DEADLINE
// Set slot S's expiration to D and mark dirty. Used on restore too.
// Return 1 in V for EXPIRE.
set_expiry:
    store D, S, EXPIRY
    if_zero D, expiry_set
    load V, M, NEXT_EXPIRY
    if_zero V, earlier_expiry
    cmpr D, V
    jae expiry_set
earlier_expiry:
    store D, M, NEXT_EXPIRY
expiry_set:
    changed
    ret

// Scan at most V bytes plus the last record. Between calls [N,P) is a gap.
// Every slot points into the packed prefix or the unscanned suffix. Appends
// extend the suffix, and retiring a record in the prefix is safe: the next
// pass will reclaim it. Never yield in the middle of moving a record.
compact:
    store S, M, EVENT
    load P, M, SCAN
    load N, M, DEST
    if_nonzero P, compact_resume
    offset P, M, HEAP
    reg N, P                        // read at P, write at N
compact_resume:
    sum V, P
    store V, M, SCAN_STOP
compact_record:
    load V, M, HEAP_USED
    sum V, M
    plus V, HEAP
    cmpr P, V
    jae compacted
    load V, M, SCAN_STOP
    cmpr P, V
    jae compact_pause
    load E, P, 0
    reg F, E
    rshift F, 32
    mask E, 0x7fffffff
    if_zero E, compact_next
    reg S, M
    sum S, E
    invoke footprint
    reg V, C                        // drop any slack at the end of the record
    lshift V, 32
    sum V, E
    store V, N, 0
    offset B, P, RECORD_WORD
    offset A, N, RECORD_WORD
    store A, S, DATA
    sum N, C
    minus C, RECORD_WORD
    cmpr A, B
    je compact_next
    copy
compact_next:
    sum P, F
    jmp compact_record
compact_pause:
    store P, M, SCAN
    store N, M, DEST
    jmp compact_done
compacted:
    num V, 0
    store V, M, SCAN
    reg C, N
    diff C, M
    num D, HEAP
    diff C, D
    load B, M, HEAP_USED
    store C, M, HEAP_USED
    load D, M, HEAP_TOUCHED
    cmpr B, D
    jae touched_known
    reg B, D
touched_known:
    store B, M, HEAP_TOUCHED
    // Return the tail to the kernel once it outgrows the store. Keeping a
    // smaller tail avoids page faults while keys are being overwritten.
    reg V, B
    diff V, C
    offset D, C, 65536
    cmpr V, D
    jbe compact_done
    sum B, M
    plus B, HEAP
    offset A, N, PAGE_MAX-1
    mask A, -PAGE_MAX
    reg V, A                        // the bytes before A stay
    diff V, M
    num D, HEAP
    diff V, D
    store V, M, HEAP_TOUCHED
    diff B, A
    num C, 4                        // MADV_DONTNEED
    sc NR_madvise
compact_done:
    load S, M, EVENT
    ret
