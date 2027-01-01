"""Command dispatch, strings, databases, expiration and key limits."""
import random
import time

from common import LARGEST, LIMIT, check, connect, error, frame, receive, request, scan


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


def scanning(port):
    with connect(port) as c:
        assert scan(c) == []
        long = bytes(range(256))
        names = [b"k%d" % i for i in range(300)] + [b"", long, b"*", b"a]b"]
        for name in names:
            check(c, b"+OK", "SET", name, "x")
        check(c, b"+OK", "SET", "late", "x", "PX", 60000)
        check(c, b"+OK", "SET", "gone", "x", "PX", 1)
        time.sleep(0.05)
        every = sorted(names + [b"late"])
        for options in [(), ("COUNT", 1), ("count", 7), ("COUNT", 10**9), ("MATCH", "*"),
                        ("match", "**", "Count", 50)]:
            assert sorted(scan(c, *options)) == every, options
        for kind, want in [("string", names + [b"late"]),
                           ("strinG", names + [b"late"]),
                           ("streng", []), ("", [])]:
            assert sorted(scan(c, "TYPE", kind)) == sorted(want), kind
        assert len(scan(c, "TYPE", "string", "COUNT", 40, "MATCH", "k29?")) == 10
        for pattern, want in [
                ("k1", [b"k1"]), ("k?", [b"k%d" % i for i in range(10)]), ("", [b""]),
                ("\\*", [b"*"]), ("K1", []), ("k29[7-9]", [b"k297", b"k298", b"k299"]),
                ("k29[^1-9]", [b"k290"]), ("k[9-8]", [b"k8", b"k9"]), ("a[]]b", []),
                ("a[\\]]b", [b"a]b"]), ("*9*9", [b"k%d99" % i for i in (1, 2)] + [b"k99"]),
                (b"\0*\xff", [long])]:
            assert sorted(scan(c, "MATCH", pattern)) == sorted(want), pattern
        for cursor in (LIMIT, 99999, 2**63 - 1, -1):
            check(c, [b"$0", []], "SCAN", cursor)
        for args in [(), ("x",), ("",), (2**64,), (0, "COUNT"), (0, "COUNT", 0),
                     (0, "COUNT", -1), (0, "COUNT", "x"), (0, "MATCH"), (0, "LIMIT", 1),
                     (0, "TYPO", "string"), (0, "MATCH", "*", "x"), (0, "MATCH", "a" * 1025)]:
            error(c, "SCAN", *args)
        check(c, [b"$0", []], "SCAN", 0, "MATCH", "*a" * 512, "COUNT", 1000)

        # Keys that stay must all appear while others come, go and move.
        seen, cursor, step = set(), b"0", 0
        while True:
            cursor, page = request(c, "SCAN", cursor, "COUNT", 5)
            cursor = cursor[1:]
            seen.update(k[1:] for k in page)
            if cursor == b"0":
                break
            check(c, b"+OK", "SET", "t%d" % step, "y" * 3000)
            check(c, b"+OK", "SET", "k%d" % step, "y" * (step * 50))
            check(c, b":%d" % (step > 1), "DEL", "t%d" % (step - 2))
            step += 1
            assert step < 1000, "the scan does not end"
        assert seen >= set(every)
        for key in scan(c, "COUNT", 1000):
            check(c, b":1", "DEL", key)
        assert scan(c) == []


def databases(port):
    # The same names in every database, against a model. Needs an empty store.
    rng, model, db = random.Random(5), {}, 0
    with connect(port) as c, connect(port) as other:
        for bad in (16, -1, 2**63 - 1, 2**64, "x", ""):
            check(c, b"-ERR value is not an integer or out of range", "SELECT", bad)
        error(c, "SELECT")
        error(c, "SELECT", 1, 2)
        for n in range(16):
            check(c, b"+OK", "sElEcT", n)
            check(c, None, "GET", "same")
            check(c, b"+OK", "SET", "same", n)
            check(c, b"+OK", "SET", b"k" * 256, n)
        check(c, b"$15", "GET", "same")
        check(other, b"$0", "GET", "same")  # other clients keep their database
        check(other, b"+OK", "SELECT", 7)
        check(other, b"$7", "GET", b"k" * 256)
        check(c, b"$15", "GET", "same")
        error(c, "SELECT", 16)
        check(c, b"$15", "GET", "same")  # a failed SELECT changes nothing
        check(c, [b"$15", None], "MGET", "same", "other")
        for n in range(16):
            check(c, b"+OK", "SELECT", n)
            assert sorted(scan(c)) == [b"k" * 256, b"same"]
            check(c, b":2", "DEL", "same", b"k" * 256)
            assert scan(c) == []

        requests, expected = [("SELECT", 0)], [b"+OK"]
        for _ in range(6000):
            key = b"k%d" % rng.randrange(12)
            at = (db, key)
            op = rng.choice(("SELECT", "SET", "SET", "GET", "INCR", "DEL", "EXPIRE"))
            if op == "SELECT":
                db = rng.randrange(16)
                args, want = (op, db), b"+OK"
            elif op == "SET":
                model[at] = b"%d" % rng.randrange(10**rng.randrange(1, 17))
                args, want = (op, key, model[at]), b"+OK"
            elif op == "GET":
                args, want = (op, key), b"$" + model[at] if at in model else None
            elif op == "INCR":
                model[at] = b"%d" % (int(model.get(at, 0)) + 1)
                args, want = (op, key), b":" + model[at]
            elif op == "DEL":
                args, want = (op, key), b":%d" % (model.pop(at, None) is not None)
            else:
                args, want = (op, key, 0), b":%d" % (model.pop(at, None) is not None)
            requests.append(args)
            expected.append(want)
        for i in range(0, len(requests), 200):
            c[0].sendall(b"".join(frame(*r) for r in requests[i:i + 200]))
            for r, want in zip(requests[i:i + 200], expected[i:i + 200]):
                got = receive(c[1])
                assert got == want, (r, want, got)
        for n in range(16):
            check(c, b"+OK", "SELECT", n)
            keys = [k for d, k in model if d == n]
            assert sorted(scan(c, "COUNT", 100)) == sorted(keys)
            check(c, b":%d" % len(keys), "DBSIZE")
            for key in keys:
                check(c, b"$" + model[n, key], "GET", key)
                check(c, b":1", "DEL", key)
    with connect(port) as c:
        check(c, [b"$0", []], "SCAN", 0, "COUNT", 1000)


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
