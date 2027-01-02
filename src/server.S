// One register convention for both Linux ABIs. A..F are syscall arguments,
// V is a result, M points to the arena, H to the client, S to a key slot.
// P and N are scratch across routines unless the caller documents otherwise.
#if defined(__x86_64__)
#include "amd64/macros.inc"
#elif defined(__aarch64__)
#include "arm64/macros.inc"
#else
#error unsupported Linux architecture
#endif

// Unused pages of this anonymous mapping are allocated on demand.
.set POLLER, 0
.set LISTENER, 8
.set EVENT, 16
.set CLOCK, 32
.set ARGC, 48
.set FREE, 56                       // offset of first released slot, 0 if none
.set ARGS, 64                       // 16 pairs of pointer, length
.set CLIENTS_END, 320
.set DEADLINE, 328
.set EVENT_NEXT, 336
.set EVENT_END, 344
.set OFFLINE, 352                   // ms between the snapshot and its load
.set DIGITS_END, 384
.set DIRTY, 384                     // 1 if there are changes to save
.set ARMED, 392                     // 1 if the save timer is running
.set CHILD, 400                     // pid of the process syncing a snapshot
.set TIMER, 408                     // timerfd, zero if saving is off
.set SAVE_DELAY, 416                // struct itimerspec
.set EVENTS, 448
.set HEAP_USED, 1024                // bytes of the heap in use, dead or alive
.set HEAP_LIVE, 1032                // bytes that would remain after compaction
.set HEAP_TOUCHED, 1040             // bytes the kernel may still back with pages
.set FRESH, 1048                    // first slot that was never used
.set NEXT_EXPIRY, 1056              // lower bound on expirations, 0 if none
.set SCAN, 1064                     // next heap record or 0 between passes
.set DEST, 1072                     // end of the compacted prefix
.set SCAN_STOP, 1080                // stop before starting a record here or later
.set VDSO_CLOCK, 1088
.set MSG, 1096                      // struct msghdr, zero except iov and iovlen
.set VECTORS, MSG+56                // prefix, borrowed payload, CRLF
// Command scratch, shared by all clients. No command yields mid-reply.
.set KIND, 1200
.set FIELD, 1208
.set FIELD_LEN, 1216
.set PAYLOAD, 1224
.set PAYLOAD_LEN, 1232
.set RANK, 1240
.set NEGATIVE, 1248
.set ARG_POS, 1256
.set ARG_END, 1264
.set ITEM_END, 1272
.set MODIFIED, 1280
.set REMOVING, 1288
.set RANGE_START, 1296
.set RANGE_STOP, 1304
.set REVERSED, 1312
.set SCORES, 1320                   // 0 = names, 1 = with scores or values, 2 = values,
                                    // 3 = a single name, 4 = nested member/score pairs
.set BULK_PTR, 1328
.set BULK_LEN, 1336
.set CONDITION, 1344               // 1 = NX, 2 = XX
.set DIRECTION, 1352               // 1 = GT, 2 = LT
.set COUNT_UPDATES, 1360
.set EDITED, 1368
.set INCREMENTING, 1376
.set RANGE_MODE, 1384              // 0 = rank, 1 = score, 2 = lex
.set OFFSET, 1392
.set TAKE, 1400
.set LOWER, 1408                   // two bounds, each rank, text, length, exclusive
.set UPPER, LOWER+32
.set ARG_SAVED, 1472
.set GLOB, 1480                     // pattern, 0 to match every key
.set GLOB_LEN, 1488
.set SCAN_COUNT, 1496
.set SCAN_KIND, 1504                // negative for any type
.set SLOT_NEXT, 1512
.set SLOT_END, 1520
.set FOUND, 1528
.set DB, 1536                       // database of the command, in place for TAG
.set PASSWORD, 1544                 // in the environment, 0 if none
.set PASSWORD_LEN, 1552
.set KEEP_TTL, 1560
.set NEW_KEYS, 1568                 // slots that MSET needs
.set AMOUNT, 1576
.set ITEMS, 1584                    // first entry of the collection, up to ITEM_END
.set ACTION, 1592                   // range: 0 = list, 1 = pop, 2 = count, 3 = remove,
                                    // 4 = remove the rest
// For INFO.
.set CONNECTED, 1600                // clients now
.set CONNECTIONS, 1608              // clients since the start
.set REJECTED, 1616                 // connections closed because of CLIENT_COUNT
.set COMMANDS, 1624
.set EXPIRED, 1632
.set SAVE_TIME, 1640                // Unix time of the last snapshot taken
.set LAST_SAVE, 1648                // and of the last one saved or loaded, 0 if none
.set SAVE_FAILED, 1656              // 1 if the last save failed
.set SECTIONS, 1664
.set DB_INDEX, 1672
.set DB_KEYS, 1680
.set DB_EXPIRES, 1688
.set SAVE_SUM, 1696                 // checksum of a snapshot, for commit only
.set LOGIN_DUE, 1704                // no client has to log in before, 0 if none
.set SLOTS, 1728
.set KEY_COUNT, 65536
.set KEY_MAX, 256
.set VALUE_MAX, 65536
.set MEMORY_MAX, 268435456          // 256 MiB of live records
.set TAG, 0                         // key hash << 16 | database << 9 | key length + 1
.set DB_SHIFT, 9
.set DB_COUNT, 16
.set DB_MASK, (DB_COUNT-1)<<DB_SHIFT
.set KEY_MASK, (1<<DB_SHIFT)-1
.set VAL_LEN, 8                     // low 24 bits length, high byte type
.set HASH, 1
.set ZSET, 2
.set SET, 3
.set LIST, 4
.set PAIR, 16                       // name length, payload length, score rank
.set NEXT, 12                       // 32-bit arena offset, 0 ends a chain
.set EXPIRY, 16                     // absolute monotonic ms, zero for persistent
.set DATA, 24                       // key bytes in the heap, then the value
.set ENTRY_SIZE, 32
.set BUCKETS, SLOTS+ENTRY_SIZE*KEY_COUNT
.set BUCKET_COUNT, 65536            // a power of two
.set KEY_FACTOR, 0x2545f4914f6cdd1d // independent of the on-disk checksum

// The mapping starts on a kernel page boundary. Keep each client on its own
// pages so disconnect can discard the entire slot on 4, 16 and 64 KiB kernels.
.set PAGE_MAX, 65536
.set CLIENTS, (BUCKETS+4*BUCKET_COUNT+PAGE_MAX-1)/PAGE_MAX*PAGE_MAX
.set CLIENT_COUNT, 32
.set FD, 0
.set USED, 8
.set TX_PTR, 16
.set TX_LEFT, 24
.set CURSOR, 32
.set CLOSING, 40
.set INTEREST, 48                   // events registered with epoll
.set CLIENT_DB, 56                  // selected database, in place for TAG
.set LOCKED, 64                     // nonzero until AUTH or HELLO AUTH succeeds
.set LOGIN_BY, 72                   // close the client if it is still locked then
.set PROTO, 80                      // RESP version for replies on this connection
.set CLIENT_ID, 88
.set INPUT, 96
.set CAPACITY, VALUE_MAX+4096        // one encoded request
.set OUTPUT, INPUT+CAPACITY
.set REPLY_MAX, 16+15*(VALUE_MAX+16) // MGET can repeat a maximum-size value
.set OUTPUT_SIZE, REPLY_MAX+16368    // demand-paged, plus a batch of small replies
.set STRIDE, (OUTPUT+OUTPUT_SIZE+PAGE_MAX-1)/PAGE_MAX*PAGE_MAX
.set DIRECT_MIN, 16384              // this reply always ends a batch
.set MAX_EVENTS, CLIENT_COUNT+3
.set LOGIN_MS, 10000
// Seconds until the first probe of a silent connection and between probes. After
// so many without an answer the kernel reports an error and the client is closed.
.set KEEP_IDLE, 60
.set KEEP_INTERVAL, 10
.set KEEP_PROBES, 3
.set RECORD_WORD, 8                 // heap record: size << 32 | slot offset
.set HEAP, CLIENTS+CLIENT_COUNT*STRIDE
// Start a pass at 50% slack. Leave extra space for new writes during the pass.
.set HEAP_SIZE, MEMORY_MAX/2*3+4194304
.set SCAN_BYTES, 262144
// Nothing else may share the last page of the heap.
.set SAVE_BUFFER, (HEAP+HEAP_SIZE+PAGE_MAX-1)/PAGE_MAX*PAGE_MAX
.set SAVE_BUFFER_SIZE, 32768
.set SAVE_IOV, SAVE_BUFFER+SAVE_BUFFER_SIZE
.set SAVE_IOV_SIZE, 4096
.set SAVE_STACK_END, SAVE_IOV+SAVE_IOV_SIZE+4096
// Stage an entire multi-field write before replacing a live value. Ranges
// reuse WORK for a transient index of entry addresses.
.set WORK, SAVE_STACK_END
.set WORK_SIZE, 2*CAPACITY+4096
.set TEMP, WORK+WORK_SIZE
.set DECIMAL, TEMP+WORK_SIZE+512
.set ARENA_SIZE, DECIMAL+CAPACITY+512
// Values of epoll_event.data that are not a client.
.set LISTENER_EVENT, 0
.set TIMER_EVENT, 1
.set SIGNAL_EVENT, 2

// Enforce the layout even when changing the size limits.
.if BUCKETS > 0x7fffffff
    .error "slot offsets must fit the record header and bucket links"
.endif
.if EVENTS + EVENT_SIZE * MAX_EVENTS > HEAP_USED
    .error "event buffer overlaps heap counters"
.endif
.if DIRECT_MIN <= OUTPUT_SIZE-REPLY_MAX || VECTORS+48 > KIND
    .error "direct replies must flush immediately and fit in the arena header"
.endif
.if REPLY_MAX > OUTPUT_SIZE
    .error "output buffer cannot fit a bulk reply"
.endif
.if KEY_MAX+1 > KEY_MASK || DB_MASK > 65535
    .error "key length and database must fit the tag"
.endif

.include "elf.inc"
    num A, 0
    num B, ARENA_SIZE
    num C, 3                        // PROT_READ | PROT_WRITE
    num D, 34                       // MAP_PRIVATE | MAP_ANONYMOUS
    num E, -1
    num F, 0
    sc NR_mmap
    cmpi V, 0
    jl fatal
    reg M, V
    reg A, M                        // a huge page would back a few keys with 2 MiB
    num B, ARENA_SIZE
    num C, 15                       // MADV_NOHUGEPAGE
    sc NR_madvise
    reg P, INITIAL_SP
    dispatch read_env
    dispatch resolve_clock
    offset V, M, VECTORS
    store V, M, MSG+16
    num V, 3
    store V, M, MSG+24
    address V, bulk_end
    store V, M, VECTORS+32
    num V, 2
    store V, M, VECTORS+40
    offset S, M, SLOTS
    store S, M, FRESH
    offset P, M, CLIENTS+CLIENT_COUNT*STRIDE
    store P, M, CLIENTS_END
    dispatch load_store

    num A, 2                        // socket(AF_INET, SOCK_STREAM | SOCK_NONBLOCK, 0)
    num B, 2049
    num C, 0
    sc NR_socket
    cmpi V, 0
    jl fatal
    store V, M, LISTENER
    address P, listener_options
set_option:
    load A, M, LISTENER
    read8 B, P
    read8 C, P, 1
    read8 V, P, 2
    store V, M, EVENT
    offset D, M, EVENT
    num E, 4
    sc NR_setsockopt
    cmpi V, 0
    jl fatal
    plus P, 3
    read8 V, P
    if_nonzero V, set_option
    load A, M, LISTENER
    address B, listen_addr
    num C, 16
    sc NR_bind
    cmpi V, 0
    jl no_port
    load A, M, LISTENER
    num B, 64
    sc NR_listen
    cmpi V, 0
    jl no_port
    num A, 0
    sc NR_epoll_create1
    cmpi V, 0
    jl fatal
    store V, M, POLLER
    num H, LISTENER_EVENT
    load C, M, LISTENER
    num B, 1                        // EPOLL_CTL_ADD
    num V, 1                        // EPOLLIN
    dispatch watch
    cmpi V, 0
    jl fatal

    // Receive SIGINT and SIGTERM as events. PID 1 would ignore them otherwise.
    num V, 0x4002
    store V, M, EVENT
    num A, 0                        // SIG_BLOCK
    offset B, M, EVENT
    num C, 0
    num D, 8
    sc NR_rt_sigprocmask
    num A, -1
    num C, 8
    num D, 0
    sc NR_signalfd4
    cmpi V, 0
    jl fatal
    reg C, V
    num B, 1                        // EPOLL_CTL_ADD
    num V, 1                        // EPOLLIN
    num H, SIGNAL_EVENT
    dispatch watch
    cmpi V, 0
    jl fatal
    dispatch start_saving
    load V, M, PASSWORD
    if_nonzero V, announce
    address B, str_no_password
    dispatch complain
announce:
    address B, str_ready
    dispatch complain

// Level-triggered events arrive in batches. A client appears at most once per
// batch and only its own event closes it, so no entry outlives its client.
// Never keep pointers into a second client's buffers across events.
poll:
    load V, M, DIRTY
    load C, M, ARMED
    cmpr V, C
    jbe poll_heap
    dispatch arm_timer
poll_heap:
    load V, M, SCAN
    if_nonzero V, poll_compact
    load V, M, HEAP_USED            // compact when dead bytes exceed half of the
    load C, M, HEAP_LIVE            // live ones, so each write pays a fixed share
    diff V, C
    rshift C, 1
    plus C, 32768
    cmpr V, C
    jbe poll_events
poll_compact:
    num V, SCAN_BYTES
    dispatch compact
poll_events:
    num D, -1
    load V, M, LOGIN_DUE
    if_zero V, poll_slice
    num NOW, 0
    dispatch clock
    load D, M, LOGIN_DUE
    diff D, NOW
    cmpi D, 0
    jg poll_slice                   // wait no longer than that
    // Close one late client and come back, or find the next deadline. The last
    // batch of events is done, so this cannot leave one for a closed client.
    num D, 0
    offset H, M, CLIENTS
    load N, M, CLIENTS_END
login_client:
    load V, H, FD
    if_zero V, login_next
    load V, H, LOCKED
    if_zero V, login_next
    load V, H, LOGIN_BY
    cmpr V, NOW
    jbe disconnect
    if_zero D, login_earlier
    cmpr V, D
    jae login_next
login_earlier:
    reg D, V
login_next:
    plus H, STRIDE
    cmpr H, N
    jb login_client
    store D, M, LOGIN_DUE
    jmp poll_events
poll_slice:
    load V, M, SCAN
    if_zero V, poll_wait
    num D, 0                        // service ready clients between slices
poll_wait:
    load A, M, POLLER
    offset B, M, EVENTS
    num C, MAX_EVENTS
    num E, 0
    num F, 8
    sc NR_epoll_pwait
    cmpi V, -4                      // EINTR
    je poll_events
    cmpi V, 0
    jl fatal
    je poll_heap
    offset P, M, EVENTS
    scale V, EVENT_SIZE
    sum V, P
    store V, M, EVENT_END
    jmp take_event
wait_event:
    load P, M, EVENT_NEXT
    load V, M, EVENT_END
    cmpr P, V
    jae poll
take_event:
    load H, P, EVENT_DATA
    plus P, EVENT_SIZE
    store P, M, EVENT_NEXT
    num NOW, 0                      // sampled on demand by clock
    cmpi H, SIGNAL_EVENT
    je shutdown
    cmpi H, TIMER_EVENT
    je timer_fired
    jb new_client
    load V, H, TX_LEFT
    if_nonzero V, send_pending

    load A, H, FD
    offset B, H, INPUT
    load N, H, USED
    sum B, N
    num C, CAPACITY
    diff C, N
    sc NR_read
    cmpi V, -11                     // EAGAIN
    je wait_event
    cmpi V, -4
    je wait_event
    cmpi V, 0
    jle disconnect
    sum N, V
    store N, H, USED

// Run every complete frame before sending, so a pipeline shares one packet.
next_frame:
    load V, H, TX_LEFT
    cmpi V, OUTPUT_SIZE-REPLY_MAX
    ja flush
    load P, H, CURSOR
    load N, H, USED
    cmpr P, N
    je need_input
    offset A, H, INPUT
    reg B, A
    sum A, P
    sum B, N
    dispatch parse_frame             // V = next byte, 0 = incomplete, -1 = error
    cmpi V, 0
    jl protocol_error
    je need_input
    diff V, H
    minus V, INPUT
    store V, H, CURSOR
    dispatch execute
    load V, M, COMMANDS
    plus V, 1
    store V, M, COMMANDS
    load V, H, CLOSING
    if_zero V, next_frame
    jmp flush

need_input:
    load V, H, TX_LEFT
    if_nonzero V, flush
    // Compact the incomplete frame only once per read, even for a pipeline.
    load P, H, CURSOR
    load N, H, USED
    diff N, P
    cmpi N, CAPACITY
    jae protocol_error
    if_zero P, read_again
    offset A, H, INPUT
    reg B, A
    sum B, P
    reg C, N
    copy
    num V, 0
    store V, H, CURSOR
    store N, H, USED
read_again:
    num V, 1                        // EPOLLIN
    jmp change_interest

protocol_error:
    num V, 1
    store V, H, CLOSING
    dispatch reply_protocol
flush:
    offset V, H, OUTPUT
    store V, H, TX_PTR
    load N, M, VECTORS+24
    if_nonzero N, send_vectors
send_pending:
    load A, H, FD
    load B, H, TX_PTR
    load C, H, TX_LEFT
    num D, 16384                    // MSG_NOSIGNAL
    num E, 0
    num F, 0
    sc NR_sendto
    cmpi V, -4
    je send_pending
    cmpi V, -11
    je blocked
    cmpi V, 0
    jle disconnect
    sum B, V
    diff C, V
    store B, H, TX_PTR
    store C, H, TX_LEFT
    if_nonzero C, send_pending
    load V, H, CLOSING
    if_nonzero V, disconnect
    jmp next_frame

// Borrowed bytes are only valid until the next command. A short send must
// materialize the reply before any other client can mutate or move its data.
send_vectors:
    load A, H, FD
    offset B, M, MSG
    num C, 16384                    // MSG_NOSIGNAL
    sc NR_sendmsg
    cmpi V, -4
    je send_vectors
    num D, 0
    store D, M, VECTORS+24
    load C, H, TX_LEFT
    cmpr V, C
    jne short_vector
    store D, H, TX_LEFT
    jmp next_frame
short_vector:
    cmpi V, -11                     // EAGAIN
    je copy_pending
    cmpi V, 0
    jle disconnect
    reg D, V
copy_pending:
    load A, H, TX_PTR
    reg B, A
    sum B, D
    store B, H, TX_PTR
    diff C, D
    store C, H, TX_LEFT
    load V, M, VECTORS+8
    sum A, V
    load B, M, VECTORS+16
    reg C, N
    copy
    crlf A
    jmp blocked

blocked:
    num V, 4                        // EPOLLOUT
change_interest:
    load C, H, INTEREST
    cmpr V, C
    je wait_event
    store V, H, INTEREST
    num B, 3                        // EPOLL_CTL_MOD
    load C, H, FD
    dispatch watch
    cmpi V, 0
    jl disconnect
    jmp wait_event

new_client:
    load A, M, LISTENER
    num B, 0
    num C, 0
    num D, 2048                     // SOCK_NONBLOCK
    sc NR_accept4
    cmpi V, 0
    jl wait_event
    reg C, V
    offset H, M, CLIENTS
    load N, M, CLIENTS_END
find_client:
    load V, H, FD
    if_zero V, register_client
    plus H, STRIDE
    cmpr H, N
    jb find_client
    load V, M, REJECTED
    plus V, 1
    store V, M, REJECTED
    reg A, C
    jmp close_fd
register_client:
    store C, H, FD
    store V, H, USED
    store V, H, TX_LEFT
    store V, H, CURSOR
    store V, H, CLOSING
    store V, H, CLIENT_DB
    load V, M, PASSWORD
    store V, H, LOCKED
    if_zero V, client_ready
    dispatch clock
    offset V, NOW, LOGIN_MS
    store V, H, LOGIN_BY
    load C, M, LOGIN_DUE
    if_nonzero C, client_ready      // another client is due first
    store V, M, LOGIN_DUE
client_ready:
    load C, H, FD
    load V, M, CONNECTED
    plus V, 1
    store V, M, CONNECTED
    load V, M, CONNECTIONS
    plus V, 1
    store V, M, CONNECTIONS
    store V, H, CLIENT_ID
    num V, 2
    store V, H, PROTO
    num B, 1
    num V, 1
    store V, H, INTEREST
    dispatch watch
    cmpi V, 0
    jge wait_event
disconnect:
    load V, M, CONNECTED
    minus V, 1
    store V, M, CONNECTED
    // A process that saves a snapshot has a copy of this socket. Until it exits,
    // closing alone would neither end the events nor tell the client.
    load C, H, FD
    num B, 2                        // EPOLL_CTL_DEL
    dispatch watch
    load A, H, FD
    num B, 2                        // SHUT_RDWR
    sc NR_shutdown
    load S, H, FD
    num V, 0
    store V, H, FD                  // free the slot even if madvise fails
    reg A, H
    num B, STRIDE
    num C, 4                        // MADV_DONTNEED: drop request and reply pages
    sc NR_madvise
    reg A, S
close_fd:
    sc NR_close
    jmp wait_event

watch:
    store V, M, EVENT
    store H, M, EVENT+EVENT_DATA
    load A, M, POLLER
    offset D, M, EVENT
    sc NR_epoll_ctl
    ret
no_port:
    address B, str_no_port
    jmp die
fatal:
    num A, 1
    sc NR_exit

    memory_routines
#include "strings.inc"
#include "env.inc"
#include "vdso.inc"
#include "resp.inc"
#include "heap.inc"
#include "commands.inc"
#include "auth.inc"
#include "collections.inc"
#include "scores.inc"
#include "ranges.inc"
#include "sets.inc"
#include "lists.inc"
#include "scan.inc"
#include "persist.inc"
#include "info.inc"
#if defined(__aarch64__)
    .ltorg                          // include the literal pool in the ELF segment
#endif
// The level, number and value of each option. Accepted sockets inherit them.
listener_options:
    .byte 1, 2, 1                   // SO_REUSEADDR, as connections of the previous
                                    // server can hold the port for a minute
    .byte 1, 9, 1                   // SO_KEEPALIVE
    .byte 6, 1, 1                   // TCP_NODELAY
    .byte 6, 4, KEEP_IDLE           // TCP_KEEPIDLE
    .byte 6, 5, KEEP_INTERVAL       // TCP_KEEPINTVL
    .byte 6, 6, KEEP_PROBES         // TCP_KEEPCNT
    .byte 0
listen_addr:
    .byte 2, 0, 0x18, 0xeb         // 0.0.0.0:6379
    .zero 12
end:
