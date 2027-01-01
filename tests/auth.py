"""Authentication and idle clients."""
import contextlib
import subprocess
import time

from common import (LARGEST, LOCKED, check, connect, container_log, error, frame, hello_id,
                    receive, report, request, server, wait_for)


def authentication(arch):
    denied = b"-WRONGPASS invalid username-password pair or user is disabled."
    # Near misses of the name must not set a password.
    with server(arch, env=["MOVKV_PA=x", "MOVKV_PASSWORDS=x", "XMOVKV_PASSWORD=x",
                           "movkv_password=x"]) as port, connect(port) as c:
        check(c, b"+PONG", "PING")
        check(c, b"-ERR AUTH called without any password configured", "AUTH", "x")
        check(c, b"+OK", "AUTH", "default", "x")
        check(c, denied, "AUTH", "admin", "x")
        check(c, denied, "HELLO", 3, "AUTH", "admin", "x")
        hello_id(request(c, "HELLO", 2, "AUTH", "default", "x"), 2)
        check(c, b"+PONG", "PING")

    for secret in ("s", "p=a ss\u0456\u20ac", "0123456789abcdef" * 20):
        raw = secret.encode()
        with server(arch, env=["A=1", "MOVKV_PASSWORD=" + secret, "Z=2"]) as port:
            with connect(port) as c, connect(port) as other:
                for args in [("GET", "k"), ("SET", "k", "stolen"), ("DEL", "k"), ("PING",),
                             ("SELECT", 1), ("SCAN", 0), ("INFO",), ("CONFIG", "GET", "*"),
                             ("CLIENT", "SETNAME", "x"), ("NOSUCH",), ("",), ("AUTHX", raw),
                             ("HELLO",), ("HELLO", 2), ("HELLO", 3, "SETNAME", "x"),
                             ("HELLX", 3), ("AUT", raw), (LARGEST,)]:
                    check(c, LOCKED, *args)
                # Even valid credentials cannot unlock a malformed HELLO.
                for tail in [("SETNAME",), ("SETNAME", "app", "x"), ("oops",)]:
                    error(c, "HELLO", 3, "AUTH", "default", raw, *tail)
                check(c, denied, "HELLO", 3, "AUTH", "Default", raw)
                check(c, denied, "HELLO", 3, "AUTH", "default", raw + b"x")
                check(c, LOCKED, "PING")
                for bad in (b"", raw[:-1], raw + b"x", raw + b"\0", b"X" + raw[1:],
                            raw[:-1] + b"X", raw.swapcase(), raw * 2, LARGEST):
                    if bad != raw:
                        check(c, denied, "AUTH", bad)
                        check(c, denied, "AUTH", "default", bad)
                for user in ("", "root", "Default", "default ", "defaulT"):
                    check(c, denied, "AUTH", user, raw)
                error(c, "AUTH")
                error(c, "AUTH", "default", raw, "x")
                check(c, LOCKED, "GET", "k")
                # A pipeline unlocks in the middle, and nothing ran before that.
                c[0].sendall(frame("SET", "k", "early") + frame("aUtH", raw)
                             + frame("GET", "k") + frame("SET", "k", "v"))
                assert [receive(c[1]) for _ in range(4)] == [LOCKED, b"+OK", None, b"+OK"]
                check(c, denied, "AUTH", raw + b"x")
                check(c, b"$v", "GET", "k")
                check(other, LOCKED, "GET", "k")
                other[0].sendall(frame("hElLo", 3, "aUtH", "default", raw, "SETNAME", "app")
                                 + frame("GET", "k"))
                ident = hello_id(receive(other[1]), 3)
                assert receive(other[1]) == b"$v"
                check(other, denied, "HELLO", 2, "AUTH", "default", raw + b"x")
                assert hello_id(request(other, "HELLO"), 3) == ident
                check(other, b"$v", "GET", "k")
            # A new connection may reuse the slot of an unlocked one.
            with connect(port) as c:
                check(c, LOCKED, "GET", "k")
                hello_id(request(c, "HELLO", 2, "SETNAME", "app", "AUTH", "default", raw), 2)
                check(c, b"$v", "GET", "k")
            with connect(port) as c:
                check(c, b"+OK", "QUIT")
            time.sleep(0.2)
            assert container_log(port) == (b"movkv: no writable /data, keys live in memory only\n"
                                           b"movkv: ready on port 6379\n")
    result = subprocess.run(["docker", "run", "--rm", "--platform", "linux/" + arch,
                             "-e", "MOVKV_PASSWORD=", "movkv:" + arch],
                            timeout=20, capture_output=True)
    assert result.returncode == 1 and b"MOVKV_PASSWORD is empty" in result.stderr, result
    print("authentication OK")


def silent_clients(arch):
    # Clients that never log in must not use up the connections. Without a password, or
    # after AUTH, a connection can be idle for as long as it likes.
    with server(arch) as open_port, connect(open_port) as idle, \
            server(arch, env=["MOVKV_PASSWORD=s"]) as port, connect(port) as c:
        def connected():
            return int(report(c, "clients")["Clients"]["connected_clients"])

        check(c, b"+OK", "AUTH", "s")
        with contextlib.ExitStack() as stack:
            start = time.monotonic()
            silent = [stack.enter_context(connect(port)) for _ in range(31)]
            kept = silent.pop(0)
            check(kept, b"+OK", "AUTH", "s")
            check(silent[0], LOCKED, "PING")
            check(silent[1], b"-WRONGPASS invalid username-password pair or user is disabled.", "AUTH", "x")
            silent[2][0].sendall(frame("AUTH", "s")[:-3])
            wait_for(connected, lambda count: count == 32)
            with connect(port) as extra:
                assert extra[1].read() == b""
            while time.monotonic() - start < 9:  # other requests do not change the deadline
                assert connected() == 32
                time.sleep(0.01)
            for conn, stream in silent:
                assert stream.read() == b""
            assert 9.5 < time.monotonic() - start < 14
            wait_for(connected, lambda count: count == 2)
            for _ in range(30):
                check(stack.enter_context(connect(port)), b"+OK", "AUTH", "s")
            assert connected() == 32
            check(kept, b"+PONG", "PING")
        check(idle, b"+PONG", "PING")
    print("silent clients OK")
