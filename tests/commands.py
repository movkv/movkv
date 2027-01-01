"""Command dispatch, strings, databases, expiration and key limits."""
import time

from common import LARGEST, check, connect, error, request


def basic(port):
    with connect(port) as c:
        check(c, b"$abc", "pInG", "abc")
        for cmd in ("", "g", "ge", "getx", "pingx", "expir", "expirx",
                    "persis", "persisx", "persistx", b"GET\x00"):
            check(c, b"-ERR unknown command", cmd)
        for option in ("e", "exx", "PX!", b"PX\x00"):
            check(c, b"-ERR syntax error", "SET", "n", "42", option, 10)
        check(c, b"+OK", "SeT", "n", "123", "pX", 60000)
        check(c, b":1", "PeRsIsT", "n")
        check(c, b":1", "eXpIrE", "n", 60)
        check(c, b"+OK", "sET", "n", "1")
        check(c, b"$1", "gEt", "n")
        check(c, b":-1", "pTtL", "n")
        check(c, None, "GET", "missing")
        check(c, b"+OK", "set", "n", 41)
        check(c, b"$41", "GET", "n")
        check(c, b":42", "incr", "n")
        check(c, b":1", "EXPIRE", "n", 60)
        assert request(c, "TTL", "n") in (b":60", b":59")
        check(c, b":1", "DEL", "n", "n")


def edges(port):
    with connect(port) as c:
        check(c, b"+OK", "SET", b"", b"")
        check(c, b"$", "GET", b"")
        key = bytes(range(256))
        value = LARGEST
        check(c, b"+OK", "SET", key, value)
        check(c, b"$" + value, "GET", key)
        error(c, "SET", key, value + b"!")
        error(c, "SET", key + b"!", "x")
        check(c, b"$" + value, "GET", key)
        check(c, b":2", "DEL", b"", key, key)

        for value in ("", "01", "-0", "nan", "+2", "2.0", "1\x00", 2**63,
                      -(2**63) - 1, 2**63 - 1):
            check(c, b"+OK", "SET", "n", value)
            error(c, "INCR", "n")
            check(c, b"$" + str(value).encode(), "GET", "n")
        for value in (-(2**63), -100, -1, 0, 2**63 - 2):
            check(c, b"+OK", "SET", "n", value)
            check(c, b":%d" % (value + 1), "INCR", "n")
            check(c, b"$%d" % (value + 1), "GET", "n")
        for args in [("GET",), ("SET", "x"), ("MISSING",), ("INCR", "n", 2),
                     ("EXPIRE", "n", "!!!"), ("SET", "n", "x", "EX", 0)]:
            error(c, *args)
        check(c, b"$9223372036854775807", "GET", "n")
        check(c, b":1", "DEL", "n")


def expiration(port):
    with connect(port) as c:
        check(c, b":-2", "TTL", "timer")
        check(c, b":0", "EXPIRE", "timer", 15)
        check(c, b":1", "INCR", "timer")
        check(c, b":-1", "PTTL", "timer")
        check(c, b":1", "EXPIRE", "timer", 60)
        check(c, b":2", "INCR", "timer")
        assert 0 < int(request(c, "PTTL", "timer")[1:]) <= 60000
        check(c, b":1", "PERSIST", "timer")
        check(c, b":0", "PERSIST", "timer")
        check(c, b":-1", "TTL", "timer")
        check(c, b"+OK", "SET", "timer", "hello", "ex", 60)
        check(c, b"+OK", "SET", "timer", "world")
        check(c, b":-1", "TTL", "timer")
        check(c, b":1", "EXPIRE", "timer", -1)
        check(c, None, "GET", "timer")
        check(c, b"+OK", "SET", "timer", "x", "PX", 50)
        time.sleep(0.1)
        check(c, None, "GET", "timer")
        check(c, b":-2", "TTL", "timer")
