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
