.macro literal name, text
\name:
    .byte 9f - . - 1
    .ascii "\text"
9:
.endm
literal str_ok, "+OK"
literal str_pong, "+PONG"
literal str_unknown, "-ERR unknown command"
literal str_log_unknown, "movkv: unknown command "
literal str_ready, "movkv: ready on port 6379\n"
literal str_no_port, "movkv: cannot listen on port 6379\n"
literal str_arity, "-ERR wrong number of arguments"
literal str_protocol, "-ERR Protocol error"
literal str_empty, "*0"
.balign 4, 0
