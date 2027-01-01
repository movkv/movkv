// Script the return values at the SPOP syscall boundary. N is the number of
// draws. The three-draw case returns 13 bytes, EINTR, then the last 11 bytes.
// D holds the interrupt flag between those calls. Each byte is its offset + 1.
    cmpi N, 1
    je random_zero
    cmpi N, 2
    je random_partial_error
    cmpi B, 24
    jne random_retry
    num D, 1
    num C, 1
    jmp random_bytes
random_retry:
    cmpi B, 11
    jne random_error
    cmpi D, 0
    je random_finish
    num D, 0
    num V, -4
    jmp random_return
random_finish:
    num C, 14
random_bytes:
    num V, 0
random_byte:
    write8 C, A
    plus A, 1
    plus C, 1
    plus V, 1
    cmpi C, 14
    je random_return
    cmpi C, 25
    jne random_byte
    jmp random_return
random_partial_error:
    cmpi B, 16
    jne random_error
    put8 1, A
    num V, 1
    jmp random_return
random_error:
    num V, -1
    jmp random_return
random_zero:
    num V, 0
random_return:
