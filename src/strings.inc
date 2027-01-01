.macro literal name, text
\name:
    .byte 9f - . - 1
    .ascii "\text"
9:
.endm
literal str_ok, "+OK"
literal str_nil, "$-1"
literal str_pong, "+PONG"
literal str_unknown, "-ERR unknown command"
literal str_log_unknown, "movkv: unknown command "
literal str_ready, "movkv: ready on port 6379\n"
literal str_no_port, "movkv: cannot listen on port 6379\n"
literal str_arity, "-ERR wrong number of arguments"
literal str_integer, "-ERR value is not an integer or out of range"
literal str_hash_integer, "-ERR hash value is not an integer"
literal str_overflow, "-ERR increment or decrement would overflow"
literal str_protocol, "-ERR Protocol error"
literal str_limit, "-ERR key or value too large"
literal str_full, "-OOM store is full"
literal str_syntax, "-ERR syntax error"
literal str_ttl, "-ERR invalid expire time in 'set' command"
literal str_ttl_getex, "-ERR invalid expire time in 'getex' command"
literal str_type, "-WRONGTYPE Operation against a key holding the wrong kind of value"
literal str_float, "-ERR value is not a valid float"
literal str_bound, "-ERR min or max is not a float"
literal str_negative, "-ERR value is out of range, must be positive"
literal str_empty, "*0"
literal str_none, "+none"
literal str_string, "+string"
literal str_hash, "+hash"
literal str_zset, "+zset"
literal str_databases, "*2\r\n$9\r\ndatabases\r\n$2\r\n16"
.balign 4, 0
