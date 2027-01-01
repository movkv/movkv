// LOCKED holds the configured password's address until the client logs in.
// Before then, allow only AUTH, HELLO and QUIT and log nothing.
locked:
    load_pair A, C, M, ARGS
    cmpi C, 5
    je locked_hello
    cmpi C, 4
    jne reply_locked
    lower_word A
    word_is auth
    je auth
    word_is quit
    je quit
    jmp reply_locked
locked_hello:
    lower_name A, 5
    name_is hello
    je hello
    jmp reply_locked

// AUTH password, or AUTH default password. S = 0 for AUTH, or the protocol
// requested by HELLO. A failed login leaves the connection as it was.
auth:
    num S, 0
    load V, M, ARGC
    offset P, M, ARGS+16
    cmpi V, 3
    je auth_user
    cmpi V, 2
    jne reply_arity
    load A, M, PASSWORD
    if_zero A, reply_no_password
    jmp auth_compare
auth_user:
    load_pair A, C, P, 0
    plus P, 16
    cmpi C, 7
    jne reply_denied
    address B, str_default
    equal
    jne reply_denied
    load A, M, PASSWORD
    if_zero A, auth_success         // the open default user accepts any password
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
auth_success:
    if_zero S, reply_ok
    jmp hello_reply

// HELLO [version [AUTH username password] [SETNAME name]]. Validate every
// option before applying either the credentials at P or the version in S.
hello:
    load N, M, ARGC
    load S, H, PROTO
    num P, 0
    cmpi N, 1
    je hello_ready
    load_pair A, B, M, ARGS+16
    invoke integer
    if_nonzero C, reply_bad_version
    cmpi V, 2
    jb reply_no_proto
    cmpi V, 3
    ja reply_no_proto
    reg S, V
    minus N, 2
    offset F, M, ARGS+32
hello_option:
    if_zero N, hello_ready
    load_pair A, C, F, 0
    cmpi C, 4
    jne hello_name
    lower_word A
    word_is auth
    jne reply_syntax
    cmpi N, 3
    jb reply_syntax
    offset P, F, 16
    plus F, 48
    minus N, 3
    jmp hello_option
hello_name:
    cmpi C, 7
    jne reply_syntax
    lower_name A, 7
    name_is setname
    jne reply_syntax
    cmpi N, 2
    jb reply_syntax
    plus F, 32                      // like CLIENT SETNAME, ignore the name
    minus N, 2
    jmp hello_option
hello_ready:
    if_nonzero P, auth_user
    load V, H, LOCKED
    if_nonzero V, reply_locked
hello_reply:
    store S, H, PROTO
    num V, 7
    invoke reply_map
    address B, str_hello
    invoke reply_literal
    reg V, S
    invoke reply_number
    address B, str_id
    invoke reply_literal
    load V, H, CLIENT_ID
    invoke reply_number
    address B, str_role
    jmp reply_literal
