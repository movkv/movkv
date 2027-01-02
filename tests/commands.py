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


def names(port):
    # Every command in mixed case, then every name that is one letter off.
    arity, unknown = b"-ERR wrong number of arguments", b"-ERR unknown command"
    commands = """AUTH CLIENT CONFIG DBSIZE DECR DECRBY DEL EXISTS EXPIRE GET GETDEL GETEX HDEL
        HELLO HEXISTS HGET HGETALL HINCRBY HKEYS HLEN HMGET HSET HSETNX HVALS INCR INCRBY INFO
        LLEN LPOP LPUSH LRANGE LTRIM MEMORY MGET MSET PERSIST PEXPIRE PING PTTL QUIT RPOP RPUSH
        SADD SCAN SCARD SELECT SET SISMEMBER SMEMBERS SPOP SREM STRLEN TTL TYPE ZADD ZCARD ZCOUNT
        ZINCRBY ZPOPMAX ZPOPMIN ZRANGE ZRANK ZREM ZREMRANGEBYRANK ZREMRANGEBYSCORE ZREVRANGE
        ZREVRANK ZSCORE""".split()
    near = ["ZREMRANGGEBYRANK", "ZREMRANGEBYRANKX", "ZREMRANEBYSCORE", "ZREMRANGEBYLEX"]
    with connect(port) as c:
        for name in commands:
            if name not in ("HELLO", "INFO"):  # both accept zero arguments
                extra = ("a", "1") if name in ("DBSIZE", "PING", "QUIT", "ZADD") else ()
                check(c, arity, name, *extra)
                check(c, arity, name.swapcase(), *extra)
                check(c, arity, name[:2].lower() + name[2:], *extra)
            for wrong in [name[:-1], name + "x", name + "\0",
                          *(name[:i] + "j" + name[i + 1:] for i in range(len(name)))]:
                check(c, unknown, wrong, "a", "b")
            # The dispatch group uses only five bits of the first letter.
            # Control bytes and high bytes with the same bits must never match.
            for first in (ord(name[0]) & 31, ord(name[0]) | 128):
                check(c, unknown, bytes([first]) + name[1:].encode(), "a", "b")
        for wrong in near:
            check(c, unknown, wrong, "a", 0, -1)


def strings(port):
    wrong = b"-WRONGTYPE Operation against a key holding the wrong kind of value"
    syntax, number = b"-ERR syntax error", b"-ERR value is not an integer or out of range"
    overflow = b"-ERR increment or decrement would overflow"

    def ttl(key, low, high):
        left = int(request(c, "PTTL", key)[1:])
        assert low < left <= high, (key, left)

    with connect(port) as c:
        check(c, b":0", "DBSIZE")
        check(c, b":1", "HSET", "h", "f", "v")
        check(c, b":1", "ZADD", "z", 1, "m")
        check(c, b"+OK", "SET", "s", "value")
        for key, kind in [("s", b"+string"), ("h", b"+hash"), ("z", b"+zset"), ("no", b"+none")]:
            check(c, kind, "TYPE", key)
        check(c, b":4", "EXISTS", "s", "h", "no", "z", "s")
        check(c, b":0", "EXISTS", "no")
        check(c, b":3", "DBSIZE")
        check(c, b":5", "STRLEN", "s")
        check(c, b":0", "STRLEN", "no")
        check(c, b"+OK", "SELECT", 3)
        check(c, b":0", "DBSIZE")
        check(c, b":0", "EXISTS", "s")
        check(c, b"+none", "TYPE", "s")
        check(c, b"+OK", "SELECT", 0)
        for command in [("STRLEN",), ("GETDEL",), ("GETEX",), ("GETEX", "EX", 5),
                        ("INCRBY", 1), ("DECRBY", 1), ("DECR",)]:
            for key in ("h", "z"):
                args = (command[0], key, *command[1:])
                check(c, wrong, *args)
        long = bytes(range(256)) + b"!"  # longer than any key
        for args, reply in [(("EXISTS", long), b":0"), (("TYPE", long), b"+none"),
                            (("STRLEN", long), b":0"), (("GETDEL", long), None),
                            (("GETEX", long, "EX", 5), None), (("PEXPIRE", long, 5), b":0"),
                            (("SET", long, "x", "XX"), b"-ERR key or value too large"),
                            (("INCRBY", long, 1), b"-ERR key or value too large"),
                            (("MSET", "ok", "x", long, "x"), b"-ERR key or value too large"),
                            (("MSET", "ok", "x", "big", LARGEST + b"!"),
                             b"-ERR key or value too large")]:
            check(c, reply, *args)
        check(c, b":3", "DBSIZE")

        # The three uses of a conditional SET: deduplication, a lock and a session.
        check(c, b"+OK", "SET", "processed:order:123", 1, "NX", "EX", 86400)
        check(c, None, "SET", "processed:order:123", 2, "NX", "EX", 5)
        check(c, b"$1", "GET", "processed:order:123")
        ttl("processed:order:123", 86000000, 86400000)
        check(c, b"+OK", "SET", "lock:report", "worker-1", "NX", "PX", 100)
        check(c, None, "SET", "lock:report", "worker-2", "NX", "PX", 100)
        time.sleep(0.15)
        check(c, b"+OK", "SET", "lock:report", "worker-2", "NX", "PX", 5000)
        check(c, b"$worker-2", "GET", "lock:report")
        check(c, None, "SET", "session:123", "updated", "XX", "KEEPTTL")
        check(c, b":0", "EXISTS", "session:123")
        check(c, b"+OK", "SET", "session:123", "new", "EX", 60)
        for value in ("updated", "new", "x" * 5000, LARGEST, ""):
            check(c, b"+OK", "SET", "session:123", value, "XX", "KEEPTTL")
            check(c, b":%d" % len(value), "STRLEN", "session:123")
            ttl("session:123", 50000, 60000)
        check(c, b"+OK", "SET", "session:123", "x", "xx")
        check(c, b":-1", "TTL", "session:123")
        check(c, b"+OK", "SET", "session:123", "y", "KeepTtl")
        check(c, b":-1", "TTL", "session:123")
        check(c, b":3", "DEL", "processed:order:123", "lock:report", "session:123")

        check(c, None, "SET", "h", "x", "NX")  # the type does not matter
        check(c, b"+OK", "SET", "h", "x", "px", 60000, "xx")
        check(c, b"$x", "GET", "h")
        ttl("h", 50000, 60000)
        check(c, b":1", "DEL", "h")
        for options in [("NX", "XX"), ("XX", "NX"), ("EX",), ("NX", "PX"), ("EX", 5, "PX", 5),
                        ("KEEPTTL", "EX", 5), ("PX", 5, "KEEPTTL"), ("KEEPTT",), ("KEEPTTLL",),
                        ("KEEPTTX",), ("NY",), ("",), ("EX", 5, 5), ("PERSIST",), (LARGEST[:900],)]:
            check(c, syntax, "SET", "s", "lost", *options)
        for bad in ("", "x", "1.5", 2**63):
            check(c, number, "SET", "s", "lost", "NX", "EX", bad)
        for bad in (0, -1, 2**63 - 1):
            check(c, b"-ERR invalid expire time in 'set' command", "SET", "s", "lost", "EX", bad)
        check(c, b"$value", "GET", "s")

        check(c, b"$value", "GETEX", "s")
        check(c, b":-1", "PTTL", "s")
        check(c, b"$value", "GETEX", "s", "EX", 60)
        ttl("s", 50000, 60000)
        check(c, b"$value", "getex", "s")
        ttl("s", 50000, 60000)
        check(c, b"$value", "GETEX", "s", "px", 9000)
        ttl("s", 5000, 9000)
        check(c, None, "GETEX", "no", "EX", 60)
        for options in [("EX",), ("NX",), ("XX",), ("KEEPTTL",), ("EX", 5, "PX", 5), ("x", 5)]:
            check(c, syntax, "GETEX", "s", *options)
        check(c, number, "GETEX", "s", "EX", "x")
        for bad in (0, -1, 2**63 - 1):
            check(c, b"-ERR invalid expire time in 'getex' command", "GETEX", "s", "PX", bad)
        ttl("s", 5000, 9000)

        check(c, b":1", "PEXPIRE", "s", 60000)
        ttl("s", 50000, 60000)
        check(c, b":0", "PEXPIRE", "no", 100)
        check(c, number, "PEXPIRE", "s", "x")
        check(c, number, "PEXPIRE", "s", 2**63 - 1)
        check(c, b":1", "PEXPIRE", "s", 50)
        size = int(request(c, "DBSIZE")[1:])
        time.sleep(0.1)
        check(c, b":%d" % (size - 1), "DBSIZE")  # before any lookup drops the key
        check(c, b":0", "EXISTS", "s")
        check(c, b"+OK", "SET", "s", "x")
        check(c, b":1", "PEXPIRE", "s", 0)
        check(c, b"+none", "TYPE", "s")

        check(c, b"+OK", "SET", "s", "x", "EX", 60)
        check(c, b"$x", "GETDEL", "s")
        check(c, None, "GETDEL", "s")
        check(c, b"+OK", "SET", "s", "")
        check(c, b":-1", "TTL", "s")
        check(c, b"$", "GETDEL", "s")
        for size in (16383, 16384, 65536):
            # Later commands of the same pipeline must not disturb the reply.
            c[0].sendall(frame("SET", "s", LARGEST[:size]) + frame("GETDEL", "s")
                         + frame("SET", "s", b"z" * 65536) + frame("GETDEL", "s"))
            assert [receive(c[1]) for _ in range(4)] == [
                b"+OK", b"$" + LARGEST[:size], b"+OK", b"$" + b"z" * 65536]

        check(c, b":-1", "DECR", "n")
        check(c, b":9", "INCRBY", "n", 10)
        check(c, b":1", "EXPIRE", "n", 60)
        check(c, b":-11", "DECRBY", "n", 20)
        check(c, b":-8", "DECRBY", "n", -3)
        ttl("n", 50000, 60000)
        top, low = 2**63 - 1, -2**63
        for start, command, amount, result in [
                (0, "INCRBY", top, top), (0, "INCRBY", low, low), (0, "DECRBY", top, -top),
                (top, "INCRBY", 0, top), (low, "DECRBY", 0, low), (top, "INCRBY", low, -1),
                (-1, "DECRBY", top, low), (low, "INCRBY", top, -1), (1, "INCRBY", top, None),
                (top, "INCRBY", top, None), (-1, "INCRBY", low, None), (low, "INCRBY", -1, None),
                (low, "INCRBY", low, None), (-2, "DECRBY", top, None), (top, "DECRBY", -1, None),
                (-5, "DECRBY", low, None)]:
            check(c, b"+OK", "SET", "n", start)
            check(c, overflow if result is None else b":%d" % result, command, "n", amount)
            check(c, b"$%d" % (start if result is None else result), "GET", "n")
        check(c, b"+OK", "SET", "n", low)
        check(c, overflow, "DECR", "n")
        check(c, b":1", "DEL", "n")
        for command, amount, result in [("INCRBY", low, low), ("DECRBY", top, -top)]:
            check(c, b":%d" % result, command, "n", amount)
            check(c, b"$%d" % result, "GETDEL", "n")
        for bad in ("", "x", "1.0", "+1", 2**63):
            check(c, number, "INCRBY", "n", bad)
            check(c, number, "DECRBY", "n", bad)
        check(c, b":0", "EXISTS", "n")

        check(c, b"+OK", "SET", "a", "old", "EX", 60)
        check(c, b"+OK", "MSET", "a", 1, "", "", "z", "was a zset", b"\0", LARGEST[:60000])
        check(c, [b"$1", b"$", b"$was a zset", b"$" + LARGEST[:60000]],
              "MGET", "a", "", "z", b"\0")
        check(c, b":-1", "TTL", "a")
        check(c, b"+OK", "MSET", "a", "first", "b", 2, "a", "x" * 300, "ab", 3, "a", "last")
        check(c, [b"$last", b"$2", b"$3"], "MGET", "a", "b", "ab")
        check(c, b"+OK", "MSET", *(x for i in range(7) for x in ("m%d" % i, i)))
        check(c, [b"$%d" % i for i in range(7)], "MGET", *("m%d" % i for i in range(7)))
        for args in [("a",), ("a", 1, "b"), ("a", 1, "b", 2, "c")]:
            error(c, "MSET", *args)
        check(c, b"$last", "GET", "a")
        keys = scan(c)
        check(c, b":%d" % len(keys), "DBSIZE")
        check(c, b":%d" % len(keys), "DEL", *keys)
        check(c, b":0", "DBSIZE")


def scanning(port):
    with connect(port) as c:
        assert scan(c) == []
        long = bytes(range(256))
        names = [b"k%d" % i for i in range(300)] + [b"", long, b"*", b"a]b"]
        for name in names:
            check(c, b"+OK", "SET", name, "x")
        check(c, b":1", "HSET", "hash", "f", "v")
        check(c, b":1", "ZADD", "zset", 1, "m")
        check(c, b"+OK", "SET", "late", "x", "PX", 60000)
        check(c, b"+OK", "SET", "gone", "x", "PX", 1)
        time.sleep(0.05)
        every = sorted(names + [b"hash", b"zset", b"late"])
        for options in [(), ("COUNT", 1), ("count", 7), ("COUNT", 10**9), ("MATCH", "*"),
                        ("match", "**", "Count", 50)]:
            assert sorted(scan(c, *options)) == every, options
        for kind, want in [("string", names + [b"late"]), ("HASH", [b"hash"]),
                           ("zset", [b"zset"]), ("list", []), ("strinG", names + [b"late"]),
                           ("streng", []), ("", [])]:
            assert sorted(scan(c, "TYPE", kind)) == sorted(want), kind
        assert len(scan(c, "TYPE", "string", "COUNT", 40, "MATCH", "k29?")) == 10
        for pattern, want in [
                ("k1", [b"k1"]), ("k?", [b"k%d" % i for i in range(10)]), ("", [b""]),
                ("\\*", [b"*"]), ("K1", []), ("k29[7-9]", [b"k297", b"k298", b"k299"]),
                ("k29[^1-9]", [b"k290"]), ("k[9-8]", [b"k8", b"k9"]), ("a[]]b", []),
                ("a[\\]]b", [b"a]b"]), ("*9*9", [b"k%d99" % i for i in (1, 2)] + [b"k99"]),
                ("h*h", [b"hash"]), ("[hz][as]*", [b"hash", b"zset"]), (b"\0*\xff", [long])]:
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

        # Exercise every tail length and unaligned word loads. SET and MGET
        # place the same key at different offsets in the input buffer.
        keys = [key[:n] for n in range(1, 257)]
        for k in keys:
            check(c, b"+OK", "SET", k, len(k))
        for i in range(0, len(keys), 15):
            batch = keys[i:i + 15]
            check(c, [b"$%d" % len(k) for k in batch], "MGET", *batch)
            check(c, b":%d" % len(batch), "DEL", *batch)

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
