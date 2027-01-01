literal env_password, "MOVKV_PASSWORD="
literal env_interval, "MOVKV_SAVE_INTERVAL="
.balign 4, 0

// Match the name including '='. On success equal leaves A at the value.
// Even the last environment string has eight more readable bytes on the stack.
.macro env_is name
    reg A, S
    address B, \name
    read8 C, B
    plus B, 1
    equal
.endm

// Advance P from the initial stack pointer to the auxiliary vector.
read_env:
    num V, 5
    store V, M, SAVE_DELAY+16       // it_value.tv_sec
    load V, P, 0                    // skip argc, argv and NULL
    lshift V, 3
    sum P, V
    plus P, 16
next_env:
    load S, P, 0
    plus P, 8
    if_zero S, env_done
    env_is env_password
    je read_password
    env_is env_interval
    jne next_env
    invoke env_length
    invoke integer
    if_nonzero C, bad_interval
    if_zero V, bad_interval         // zero would disarm timerfd
    cmpi V, 2147483647
    ja bad_interval                 // also rejects negative values
    store V, M, SAVE_DELAY+16
    jmp next_env
bad_interval:
    address B, str_bad_interval
    jmp die
read_password:
    invoke env_length
    store A, M, PASSWORD
    store B, M, PASSWORD_LEN
    if_nonzero B, next_env
    address B, str_empty_password
    jmp die
env_done:
    ret

// B = length of the zero-terminated value at A.
env_length:
    reg B, A
env_byte:
    read8 V, B
    plus B, 1
    if_nonzero V, env_byte
    diff B, A
    minus B, 1
    ret
