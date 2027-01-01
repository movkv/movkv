// INFO and MEMORY USAGE: what the store holds and how the server is doing.
// Sections and their fields follow Redis, apart from persistence_enabled.
.set INFO_SERVER, 1
.set INFO_CLIENTS, 2
.set INFO_MEMORY, 4
.set INFO_PERSISTENCE, 8
.set INFO_STATS, 16
.set INFO_KEYSPACE, 32
.set INFO_ALL, 63

// A section is text up to a zero byte. Inside, 1 stands for the number in an
// arena word and 2 for 1 if that word is not zero. The word's offset follows.
.macro number field
    .byte 1
    .short \field
.endm
.macro flag field
    .byte 2
    .short \field
.endm
.macro decimal value
    .ascii "\value"
.endm
// Like Valkey, name the server and give clients a Redis version to check.
// ZADD and ZRANGE follow 6.2.
info_server:
    .ascii "# Server\r\nredis_version:6.2.0\r\nserver_name:movkv\r\n"
    .asciz "redis_mode:standalone\r\ntcp_port:6379\r\n"
.altmacro
info_clients:
    .ascii "# Clients\r\nconnected_clients:"
    number CONNECTED
    .ascii "\r\nmaxclients:"
    decimal %CLIENT_COUNT
    .asciz "\r\nblocked_clients:0\r\n"
info_memory:
    .ascii "# Memory\r\nused_memory:"
    number HEAP_LIVE
    .ascii "\r\nmaxmemory:"
    decimal %MEMORY_MAX
    .asciz "\r\nmaxmemory_policy:noeviction\r\n"
.noaltmacro
info_persistence:
    .ascii "# Persistence\r\nloading:0\r\npersistence_enabled:"
    flag TIMER
    .ascii "\r\nrdb_changes_since_last_save:"
    flag DIRTY
    .ascii "\r\nrdb_bgsave_in_progress:"
    flag CHILD
    .ascii "\r\nrdb_last_save_time:"
    number LAST_SAVE
    .asciz "\r\nrdb_last_bgsave_status:"
info_ok:
    .asciz "ok\r\n"
info_err:
    .asciz "err\r\n"
info_stats:
    .ascii "# Stats\r\ntotal_connections_received:"
    number CONNECTIONS
    .ascii "\r\ntotal_commands_processed:"
    number COMMANDS
    .ascii "\r\nrejected_connections:"
    number REJECTED
    .ascii "\r\nexpired_keys:"
    number EXPIRED
    .asciz "\r\nevicted_keys:0\r\n"
info_keyspace:
    .asciz "# Keyspace\r\n"
info_database:
    .ascii "db"
    number DB_INDEX
    .ascii ":keys="
    number DB_KEYS
    .ascii ",expires="
    number DB_EXPIRES
    .asciz "\r\n"

// Names that select sections: length, name, section bits.
.macro info_name name, bits
    .byte 9f - . - 1
    .ascii "\name"
9:  .byte \bits
.endm
info_names:
    info_name "server", INFO_SERVER
    info_name "clients", INFO_CLIENTS
    info_name "memory", INFO_MEMORY
    info_name "persistence", INFO_PERSISTENCE
    info_name "stats", INFO_STATS
    info_name "keyspace", INFO_KEYSPACE
    info_name "default", INFO_ALL
    info_name "all", INFO_ALL
    info_name "everything", INFO_ALL
    .byte 0
.balign 4, 0

// Like Redis, skip unknown names and return an empty string if nothing is left.
info:
    num E, INFO_ALL
    load N, M, ARGC
    offset P, M, ARGS
    cmpi N, 1
    je info_report
    num E, 0
info_argument:
    plus P, 16
    address S, info_names
info_compare:
    read8 F, S
    if_zero F, info_next
    plus S, 1
    load_pair A, C, P, 0
    cmpr C, F
    jne info_skip
info_letter:
    read8 V, A
    num D, 32                       // to lower case
    merge V, D
    read8 D, S
    cmpr V, D
    jne info_skip
    plus A, 1
    plus S, 1
    minus F, 1
    if_nonzero F, info_letter
    read8 V, S
    merge E, V
    jmp info_next
info_skip:
    sum S, F
    plus S, 1
    jmp info_compare
info_next:
    minus N, 1
    cmpi N, 1
    jne info_argument

// Build the report in TEMP. P is its end.
.macro info_section bit, text
    load V, M, SECTIONS
    mask V, \bit
    if_zero V, info_without\@
    address N, \text
    invoke info_part
info_without\@:
.endm
info_report:
    store E, M, SECTIONS
    num C, WNOHANG                  // notice a save that has just finished
    invoke collect
    offset P, M, TEMP
    info_section INFO_SERVER, info_server
    info_section INFO_CLIENTS, info_clients
    info_section INFO_MEMORY, info_memory
    load V, M, SECTIONS
    mask V, INFO_PERSISTENCE
    if_zero V, info_saved
    address N, info_persistence
    invoke info_part
    address N, info_ok
    load V, M, SAVE_FAILED
    if_zero V, info_status
    address N, info_err
info_status:
    invoke info_text
info_saved:
    info_section INFO_STATS, info_stats
    load V, M, SECTIONS
    mask V, INFO_KEYSPACE
    if_zero V, info_reply
    address N, info_keyspace
    invoke info_part
    invoke info_databases
info_reply:
    offset B, M, TEMP
    reg C, P
    diff C, B
    jmp reply_bulk

// Append section N at P, after an empty line unless it is the first one.
info_part:
    offset V, M, TEMP
    cmpr P, V
    je info_text
    crlf P
// Append the text at N with its numbers.
info_text:
    read8 V, N
    plus N, 1
    if_zero V, info_text_done
    cmpi V, 2
    jbe info_number
    write8 V, P
    plus P, 1
    jmp info_text
info_number:
    reg D, V
    load16 V, N, 0
    plus N, 2
    sum V, M
    load V, V, 0
    cmpi D, 1
    je info_format
    if_zero V, info_format
    num V, 1
info_format:
    invoke format
    reg A, P
    copy
    reg P, A
    jmp info_text
info_text_done:
    ret

// Count the keys of every database in one pass, as pairs of all keys and those
// with an expiration. Like DBSIZE, leave out expired keys. Then append a line
// for each database that has keys.
info_databases:
    invoke clock
    offset E, M, WORK
    reg A, E
    num C, DB_COUNT
    num V, 0
tally_clear:
    store_pair V, V, A, 0
    plus A, 16
    minus C, 1
    if_nonzero C, tally_clear
    offset S, M, SLOTS
tally_slot:
    load V, M, FRESH
    cmpr S, V
    jae tally_done
    load C, S, TAG
    if_zero C, tally_next
    mask C, DB_MASK
    rshift C, DB_SHIFT-4
    sum C, E
    load D, S, EXPIRY
    if_zero D, tally_key
    cmpr D, NOW
    jle tally_next
    load V, C, 8
    plus V, 1
    store V, C, 8
tally_key:
    load V, C, 0
    plus V, 1
    store V, C, 0
tally_next:
    plus S, ENTRY_SIZE
    jmp tally_slot
tally_done:
    reg S, E
    num V, 0
    store V, M, DB_INDEX
database_line:
    load V, S, 0
    if_zero V, database_next
    store V, M, DB_KEYS
    load V, S, 8
    store V, M, DB_EXPIRES
    address N, info_database
    invoke info_text
database_next:
    plus S, 16
    load V, M, DB_INDEX
    plus V, 1
    store V, M, DB_INDEX
    cmpi V, DB_COUNT
    jb database_line
    ret

// MEMORY USAGE key [SAMPLES count]. The sizes of all keys add up to used_memory,
// except for expired keys that are still in the heap. Nothing is sampled, so the
// count only has to be valid.
memory:
    load V, M, ARGC
    cmpi V, 2
    jl reply_arity
    load_pair A, C, M, ARGS+16
    cmpi C, 5
    jne unknown_subcommand
    lower_name A, 5
    name_is usage
    jne unknown_subcommand
    load V, M, ARGC
    cmpi V, 3
    jl reply_arity
    je memory_usage
    cmpi V, 5
    jne reply_syntax
    load_pair A, C, M, ARGS+48
    cmpi C, 7
    jne reply_syntax
    lower_name A, 7
    name_is samples
    jne reply_syntax
    load_pair A, B, M, ARGS+64
    invoke integer
    if_nonzero C, reply_integer_error
    cmpi V, 0
    jl reply_syntax
memory_usage:
    load_pair A, B, M, ARGS+32
    invoke lookup
    if_zero V, reply_nil
    invoke footprint
    reg V, C
    jmp reply_number
