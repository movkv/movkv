// Snapshots of the store in /data/movkv.db. The layout, in little-endian words:
//   header:  MAGIC, wall clock in ms
//   record:  kind << 40 | value length << 16 | database << 9 | key length + 1,
//            remaining TTL or 0,
//            key bytes, value bytes
//   trailer: 0, then the checksum of all bytes before it
// A snapshot is written to a temporary file, synced and renamed, so the
// previous one stays intact until the new one is complete.
.set MAGIC, 0x32305f564b564f4d         // "MOVKV_02"
.set HEADER_SIZE, 16
.set TRAILER_SIZE, 8                // without the checksum
.set SUM_SIZE, 8
.set SUM_FACTOR, 0x2545f4914f6cdd1d // odd, so that no step loses information
.set RECORD_HEAD, 16
.set SAVE_COPY_MAX, 1024           // larger records get their own iovec
.set AT_FDCWD, -100
.set WNOHANG, 1

// Map the file H at [P,N). V < 0 after an error, such as an empty file.
map_file:
    reg A, H
    num B, 0
    num C, 2                        // SEEK_END
    sc NR_lseek
    reg N, V
    num A, 0
    reg B, N
    num C, 1                        // PROT_READ
    num D, 2                        // MAP_PRIVATE
    reg E, H
    num F, 0
    sc NR_mmap
    reg P, V
    sum N, P
    ret

// Hash [P,N), at least one word, into V. The last word may overlap the one before
// it. A change inside a single word always changes the result.
checksum:
    num V, 0
    num D, SUM_FACTOR
    reg B, P
    reg C, N
    minus C, 8
sum_word:
    hash_word B
    plus B, 8
    cmpr B, C
    jb sum_word
    reg B, C
    hash_word B
    ret

// Load the snapshot, if there is one, into the empty store. Refuse to start
// on a damaged file: the next save would replace it.
load_store:
    num A, AT_FDCWD
    address B, db_path
    num C, 0x80000                  // O_RDONLY | O_CLOEXEC
    num D, 0
    sc NR_openat
    cmpi V, -2                      // ENOENT
    je load_done
    cmpi V, 0
    jl load_failed
    reg H, V
    invoke map_file
    cmpi V, 0
    jl load_failed
    reg A, H
    reg H, P                        // keep the mapping's start
    sc NR_close

    minus N, SUM_SIZE               // records are [P,N)
    reg V, N
    diff V, P
    cmpi V, HEADER_SIZE+TRAILER_SIZE
    jl load_failed
    load V, P, 0
    num D, MAGIC
    cmpr V, D
    jne load_failed
    invoke checksum
    load D, N, 0
    cmpr V, D
    jne load_failed
    num NOW, 0
    invoke clock
    num A, 0                        // CLOCK_REALTIME
    invoke read_clock
    load C, P, 8
    diff V, C                       // time spent offline
    cmpi V, 0
    jge offline_known
    num V, 0
offline_known:
    store V, M, OFFLINE
    load V, P, 8
    num D, 1000
    divide
    store V, M, LAST_SAVE
    plus P, HEADER_SIZE

load_record:
    reg V, N
    diff V, P
    cmpi V, TRAILER_SIZE
    jl load_failed
    load D, P, 0
    if_zero D, load_trailer
    cmpi V, RECORD_HEAD
    jl load_failed
    reg C, D
    mask C, 65535
    cmpi C, DB_COUNT<<DB_SHIFT
    jae load_failed
    reg V, C
    mask V, DB_MASK
    store V, M, DB
    mask C, KEY_MASK
    minus C, 1
    cmpi C, KEY_MAX
    ja load_failed
    rshift D, 16
    reg E, D
    rshift E, 24
    cmpi E, LIST
    ja load_failed
    store E, M, KIND
    mask D, 0xffffff
    cmpi D, VALUE_MAX
    ja load_failed
    load V, P, 8
    plus P, RECORD_HEAD
    store_pair P, C, M, ARGS+16
    sum P, C
    store_pair P, D, M, ARGS+32
    sum P, D
    reg E, N
    minus E, TRAILER_SIZE
    cmpr P, E
    ja load_failed
    if_zero V, load_deadline
    load D, M, OFFLINE
    cmpr V, D
    jbe load_record                 // expired while the server was down
    diff V, D
    num D, 9223372036854775307
    diff D, NOW
    cmpr V, D
    jbe load_relative
    reg V, D
load_relative:
    sum V, NOW
load_deadline:
    store V, M, DEADLINE
    // On malformed input put can run a sweep or finish a compaction.
    store_pair P, N, M, ARGS+48
    load V, M, KIND
    if_zero V, load_put
    invoke validate_pairs
load_put:
    invoke put
    if_zero S, load_failed
    invoke mark_kind
    load_pair P, N, M, ARGS+48
    jmp load_record

load_trailer:
    plus P, TRAILER_SIZE
    cmpr P, N
    jne load_failed
    reg A, H
    reg B, N
    diff B, H
    plus B, SUM_SIZE
    sc NR_munmap
    num V, 0
    store V, M, DIRTY
load_done:
    ret
load_failed:
    address B, str_load_failed
    jmp die

// Create the save timer if /data is writable. Without a volume the root file
// system is normally read-only, and the store stays in memory.
start_saving:
    num V, 1
    store V, M, ARMED               // never arm the timer unless saving works
    num A, AT_FDCWD
    address B, data_dir
    num C, 3                        // W_OK | X_OK
    sc NR_faccessat
    cmpi V, -30                     // EROFS
    je memory_only
    cmpi V, -2                      // ENOENT
    je memory_only
    if_nonzero V, save_denied
    num A, 1                        // CLOCK_MONOTONIC
    num B, 0
    sc NR_timerfd_create
    cmpi V, 0
    jl fatal
    store V, M, TIMER
    reg C, V
    num V, 0
    store V, M, ARMED
    num V, 1                        // EPOLLIN
    num B, 1                        // EPOLL_CTL_ADD
    num H, TIMER_EVENT
    invoke watch
    cmpi V, 0
    jl fatal
    ret
memory_only:
    address B, str_memory_only
    jmp complain
save_denied:
    address B, str_denied
    jmp die

// The timer runs only while there are changes to save or a child to collect,
// so an idle server never wakes up.
arm_timer:
    num V, 1
    store V, M, ARMED
    load A, M, TIMER
    num B, 0
    offset C, M, SAVE_DELAY
    num D, 0
    sc NR_timerfd_settime
    cmpi V, 0
    jl fatal
    ret

timer_fired:
    load A, M, TIMER                // reading clears the event
    offset B, M, EVENT
    num C, 8
    sc NR_read
    num V, 0
    store V, M, ARMED
    num C, WNOHANG
    dispatch collect
    load V, M, CHILD
    if_nonzero V, save_later
    load V, M, DIRTY
    if_zero V, wait_event
    dispatch snapshot
    cmpi V, 0
    jl save_error
    // The checksum and syncing take time, so a child does them. It shares this address space:
    // a copy-on-write fork could double the memory use while keys change.
    num A, 0x111                    // CLONE_VM | SIGCHLD
    offset B, M, SAVE_STACK_END
    num C, 0
    num D, 0
    num E, 0
    sc NR_clone
    if_zero V, commit
    reg P, V
    reg A, H
    sc NR_close
    cmpi P, 0
    jl save_error
    store P, M, CHILD
    num V, 0
    store V, M, DIRTY
    jmp save_later
save_error:
    num V, 1
    store V, M, SAVE_FAILED
    address B, str_retry
    dispatch complain
save_later:
    dispatch arm_timer
    jmp wait_event

// Reap the saving child with wait4 options C. A failed save leaves the store
// dirty. CHILD stays set while the child is running.
collect:
    load A, M, CHILD
    if_zero A, collected
    num V, 0
    store V, M, EVENT
    offset B, M, EVENT
    num D, 0
    sc NR_wait4
    if_zero V, collected
    num V, 0
    store V, M, CHILD
    load V, M, EVENT                // exit status
    if_zero V, save_finished
    num V, 1
    store V, M, DIRTY
    store V, M, SAVE_FAILED
    address B, str_retry
    invoke complain
collected:
    ret
save_finished:
    store V, M, SAVE_FAILED
    load V, M, SAVE_TIME
    store V, M, LAST_SAVE
    ret

// SIGTERM or SIGINT. Both are blocked outside epoll, so no command is cut short.
shutdown:
    load V, M, TIMER
    if_zero V, exit_ok
    num C, 0
    dispatch collect
    load V, M, DIRTY
    if_zero V, exit_ok
    dispatch snapshot
    cmpi V, 0
    jge commit
save_failed:
    address B, str_save_failed
    jmp die

// Write the store to the temporary file, without the checksum. Return its descriptor in H, V = 0,
// or V < 0 after an error.
snapshot:
    invoke clock
    num A, AT_FDCWD
    address B, tmp_path
    num C, 0x80242                  // O_RDWR | O_CREAT | O_TRUNC | O_CLOEXEC
    num D, 0x180                    // mode 0600
    sc NR_openat
    cmpi V, 0
    jl snapshot_done
    reg H, V
    invoke reset_save
    num V, MAGIC
    store V, P, 0
    num A, 0                        // CLOCK_REALTIME
    invoke read_clock
    store V, P, 8
    num D, 1000
    divide
    store V, M, SAVE_TIME
    plus P, HEADER_SIZE
    offset S, M, SLOTS
save_slot:
    load V, M, FRESH
    cmpr S, V
    jae save_end
    load V, S, TAG
    if_zero V, save_next
    load D, S, EXPIRY
    if_zero D, save_record
    diff D, NOW
    cmpi D, 0
    jle save_next
save_record:
    store D, P, 8
    mask V, 65535
    load32 C, S, VAL_LEN
    lshift C, 16
    sum C, V
    store C, P, 0
    plus P, RECORD_HEAD
    value_length C                  // the key and the value are adjacent
    mask V, KEY_MASK
    sum C, V
    minus C, 1
    load B, S, DATA
    cmpi C, SAVE_COPY_MAX
    ja save_direct
    reg A, P
    copy
    reg P, A
save_space:
    offset V, M, SAVE_BUFFER+SAVE_BUFFER_SIZE-RECORD_HEAD-SAVE_COPY_MAX
    cmpr P, V
    jbe save_next
save_flush:
    invoke write_out
    cmpi V, 0
    jl snapshot_failed
    jmp save_next
save_direct:
    // Queue the buffered bytes (including this header), then borrow the
    // record body. All vectors are consumed before the event loop resumes.
    reg V, P
    diff V, E
    store_pair E, V, N, 0
    store_pair B, C, N, 16
    plus N, 32
    reg E, P
    offset V, M, SAVE_IOV+SAVE_IOV_SIZE-32
    cmpr N, V
    jae save_flush
    jmp save_space
save_next:
    plus S, ENTRY_SIZE
    jmp save_slot
save_end:
    num V, 0
    store V, P, 0
    plus P, TRAILER_SIZE
    invoke write_out
    cmpi V, 0
    jge snapshot_done
snapshot_failed:
    reg A, H
    sc NR_close
    num V, -1
snapshot_done:
    ret

// [E,P) is the buffer tail not yet queued. N is the next free iovec.
reset_save:
    offset P, M, SAVE_BUFFER
    reg E, P
    offset N, M, SAVE_IOV
    ret
write_out:
    cmpr P, E
    je write_vectors
    store E, N, 0
    reg V, P
    diff V, E
    store V, N, 8
    plus N, 16
write_vectors:
    offset B, M, SAVE_IOV
    reg C, N
    diff C, B
    rshift C, 4
write_more:
    reg A, H
    sc NR_writev
    cmpi V, -4                      // EINTR
    je write_more
    cmpi V, 0
    jle write_failed
    // Consume whole vectors, then advance only the first short one.
write_advance:
    load D, B, 8
    cmpr V, D
    jb write_partial
    diff V, D
    plus B, 16
    minus C, 1
    if_zero C, reset_save
    if_nonzero V, write_advance
    jmp write_more
write_partial:
    load A, B, 0
    sum A, V
    diff D, V
    store_pair A, D, B, 0
    jmp write_more
write_failed:
    num V, -1
    ret

// Complete the temporary file H with its checksum, sync it, move it into place and
// exit. A child running this shares all memory with the server and must not change
// any of it, apart from SAVE_SUM and its own mapping.
commit:
    dispatch map_file
    cmpi V, 0
    jl save_failed
    dispatch checksum
    store V, M, SAVE_SUM
    reg A, P
    reg B, N
    diff B, P
    sc NR_munmap
    reg A, H                        // at its end since map_file
    offset B, M, SAVE_SUM
    num C, SUM_SIZE
    sc NR_write
    cmpi V, SUM_SIZE
    jne save_failed
    reg A, H
    sc NR_fsync
    cmpi V, 0
    jl save_failed
    num A, AT_FDCWD
    address B, tmp_path
    num C, AT_FDCWD
    address D, db_path
    sc NR_renameat
    cmpi V, 0
    jl save_failed
    // Make the rename durable. Some file systems cannot sync a directory.
    num A, AT_FDCWD
    address B, data_dir
    num C, 0x80000                  // O_RDONLY | O_CLOEXEC
    num D, 0
    sc NR_openat
    reg A, V
    sc NR_fsync
exit_ok:
    num A, 0
    sc NR_exit

die:
    dispatch complain
    jmp fatal
// Print the literal at B on standard error.
complain:
    read8 C, B
    plus B, 1
    num A, 2
    sc NR_write
    ret

data_dir:
    .asciz "/data"
db_path:
    .asciz "/data/movkv.db"
tmp_path:
    .asciz "/data/movkv.tmp"
literal str_load_failed, "movkv: cannot load /data/movkv.db, refusing to start\n"
literal str_denied, "movkv: /data is not writable by this user\n"
literal str_save_failed, "movkv: cannot save /data/movkv.db\n"
literal str_retry, "movkv: background save failed, trying again\n"
literal str_memory_only, "movkv: no writable /data, keys live in memory only\n"
.balign 4, 0
