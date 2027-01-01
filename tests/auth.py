"""Authentication and idle clients."""
import subprocess
import time

from common import LARGEST, LOCKED, check, connect, container_log, error, frame, receive, server


def authentication(arch):
    denied = b"-WRONGPASS invalid username-password pair or user is disabled."
    # Near misses of the name must not set a password.
    with server(arch, env=["MOVKV_PA=x", "MOVKV_PASSWORDS=x", "XMOVKV_PASSWORD=x",
                           "movkv_password=x"]) as port, connect(port) as c:
        check(c, b"+PONG", "PING")
        check(c, b"-ERR AUTH called without any password configured", "AUTH", "x")
        check(c, b"+OK", "AUTH", "default", "x")
        check(c, denied, "AUTH", "admin", "x")
        check(c, b"+PONG", "PING")

    for secret in ("s", "p=a ss\u0456\u20ac", "0123456789abcdef" * 20):
        raw = secret.encode()
        with server(arch, env=["A=1", "MOVKV_PASSWORD=" + secret, "Z=2"]) as port:
            with connect(port) as c, connect(port) as other:
                for args in [("GET", "k"), ("SET", "k", "stolen"), ("DEL", "k"), ("PING",),
                             ("SELECT", 1), ("SCAN", 0), ("INFO",), ("CONFIG", "GET", "*"),
                             ("CLIENT", "SETNAME", "x"), ("NOSUCH",), ("",), ("AUTHX", raw),
                             ("HELLX", 3), ("AUT", raw), (LARGEST,)]:
                    check(c, LOCKED, *args)
                check(c, b"-ERR unknown command", "HELLO", 3, "AUTH", "default", raw)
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
                check(other, b"+OK", "AUTH", "default", raw)
                check(other, b"$v", "GET", "k")
            # A new connection may reuse the slot of an unlocked one.
            with connect(port) as c:
                check(c, LOCKED, "GET", "k")
                check(c, b"+OK", "QUIT")
            time.sleep(0.2)
            assert container_log(port) == (b"movkv: no writable /data, keys live in memory only\n"
                                           b"movkv: ready on port 6379\n")
    result = subprocess.run(["docker", "run", "--rm", "--platform", "linux/" + arch,
                             "-e", "MOVKV_PASSWORD=", "movkv:" + arch],
                            timeout=20, capture_output=True)
    assert result.returncode == 1 and b"MOVKV_PASSWORD is empty" in result.stderr, result
    print("authentication OK")
