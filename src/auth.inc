// An optional password from the environment. Each connection keeps LOCKED, the
// password's address until AUTH succeeds. Without a password it starts at zero.

// Before AUTH, run nothing else and log nothing. Clients that try HELLO first
// expect an old server to call it unknown, and then send AUTH.
locked:
    load A, M, ARGS
    load C, M, ARGS+8
    lower_word A
    cmpi C, 5
    je locked_hello
    cmpi C, 4
    jne reply_locked
    word_is auth
    je auth
    word_is quit
    je quit
    jmp reply_locked
locked_hello:
    word_is hell
    jne reply_locked
    plus A, 1
    lower_word A
    word_is ello
    jne reply_locked
    address B, str_unknown
    jmp reply_literal

// AUTH password, or AUTH default password. There are no other users, because
// every client has full access. A failure keeps the current state.
auth:
    load V, M, ARGC
    offset P, M, ARGS+16
    cmpi V, 2
    je auth_password
    cmpi V, 3
    jne reply_arity
    load_pair A, C, P, 0
    plus P, 16
    cmpi C, 7
    jne reply_denied
    address B, str_default
    equal
    jne reply_denied
auth_password:
    load A, M, PASSWORD
    if_nonzero A, auth_compare
    load V, M, ARGC                 // like Redis, the open default user accepts
    cmpi V, 3                       // any password, but only when named
    je reply_ok
    jmp reply_no_password
auth_compare:
    load_pair B, C, P, 0
    load V, M, PASSWORD_LEN
    cmpr C, V
    jne reply_denied
    num E, 0
auth_byte:                          // always to the end, so that the time does not
    read8 V, A                      // tell how many bytes were right
    read8 N, B
    diff V, N
    merge E, V
    plus A, 1
    plus B, 1
    minus C, 1
    if_nonzero C, auth_byte
    if_nonzero E, reply_denied
    store E, H, LOCKED
    jmp reply_ok
