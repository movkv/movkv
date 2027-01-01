"""SPOP when getrandom is interrupted, short or unavailable."""
import errno
import struct

from common import check, connect, fail_syscall, frame, receive, request, server


def random_source(arch):
    # Without random bytes SPOP must fail, not pick members in a predictable order. Only
    # refuse the 24 bytes for three members: an emulator needs some random bytes too.
    size, flags = ({"index": i, "value": v, "op": "SCMP_CMP_EQ"} for i, v in ((1, 24), (2, 0)))
    failed = b"-ERR cannot get random bytes"
    with fail_syscall("getrandom", errno.EPERM, [size, flags]) as options:
        with server(arch, options=options) as port, connect(port) as c:
            check(c, b":3", "SADD", "s", "a", "b", "c")
            c[0].sendall(frame("SPOP", "s", 3) + frame("SPOP", "s", 99) + frame("PING"))
            assert [receive(c[1]) for _ in range(3)] == [failed, failed, b"+PONG"]
            check(c, [b"$a", b"$b", b"$c"], "SMEMBERS", "s")
            check(c, [], "SPOP", "s", 0)
            check(c, None, "SPOP", "no")
            assert len(request(c, "SPOP", "s", 2)) == 2
            check(c, b":1", "SCARD", "s")

    # The test image scripts short reads at the syscall boundary (tests/getrandom.inc).
    with server(arch, image="movkv-test-random") as port, connect(port) as c:
        check(c, b":10", "SADD", "s", *range(10))
        check(c, b":9", "SADD", "s", *range(10, 19))
        check(c, b":1", "EXPIRE", "s", 900)
        members = request(c, "SMEMBERS", "s")
        # A zero-byte return and a failure after one byte must leave the set intact.
        c[0].sendall(frame("SPOP", "s") + frame("SPOP", "s", 2) + frame("PING"))
        assert [receive(c[1]) for _ in range(3)] == [failed, failed, b"+PONG"]
        check(c, members, "SMEMBERS", "s")
        assert 800 < int(request(c, "TTL", "s")[1:]) <= 900
        # All 24 bytes must be consumed in order despite EINTR after byte 13.
        order = members.copy()
        for i, word in enumerate(struct.unpack("<3Q", bytes(range(1, 25)))):
            j = i + word % (len(order) - i)
            order[i], order[j] = order[j], order[i]
        check(c, order[:3], "SPOP", "s", 3)
        check(c, [m for m in members if m not in order[:3]], "SMEMBERS", "s")
        assert 800 < int(request(c, "TTL", "s")[1:]) <= 900
        check(c, b"+PONG", "PING")
    print("random source OK")
