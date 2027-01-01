"""Hashes and sorted sets."""
import random
import time

from common import LARGEST, check, connect, error, frame, receive, request


def collections(port):
    wrong = b"-WRONGTYPE Operation against a key holding the wrong kind of value"
    with connect(port) as c:
        check(c, [], "HKEYS", "h")
        check(c, None, "HGET", "h", "x")
        check(c, b":2", "hSeT", "h", "x", "old", b"\0", b"\xff", "x", "new")
        check(c, b":0", "HSET", "h", "x", "updated")
        check(c, b"$updated", "HGET", "h", "x")
        check(c, b"$\xff", "HGET", "h", b"\0")
        check(c, b":1", "HSET", "h", "", "")
        check(c, b"$", "HGET", "h", "")
        assert set(request(c, "HKEYS", "h")) == {b"$x", b"$\0", b"$"}
        check(c, [], "ZRANGE", "z", 0, -1)
        check(c, b":0", "ZREM", "z", "absent")
        check(c, b":4", "zAdD", "z", "2.50", "b", "-1.0", "a", "2.5", "aa", 0, "")
        check(c, [b"$a", b"$", b"$aa", b"$b"], "ZRANGE", "z", 0, -1)
        check(c, [b"$b", b"$2.5", b"$aa", b"$2.5"], "ZREVRANGE", "z", 0, 1, "withscores")
        check(c, [b"$", b"$a"], "ZRANGE", "z", -2, -1, "REV")
        check(c, [], "ZRANGE", "z", 0, -5)
        check(c, [], "ZREVRANGE", "z", 4, 9)
        check(c, [], "ZRANGE", "z", 2, 1)
        check(c, b":1", "ZADD", "z", -100, "b", "-.50", "c", "+3e1", "c")
        check(c, [b"$b", b"$-100", b"$a", b"$-1", b"$", b"$0", b"$aa", b"$2.5",
                  b"$c", b"$30"], "ZRANGE", "z", -100, 100, "WITHSCORES")
        for bad in ("", "nan", "1.2.3", "-", ".", "1e", "3 4", "1\x00",
                    "1e309", "-2e308", "1e-324"):
            error(c, "ZADD", "z", 1, "b", bad, "invalid")
        check(c, [b"$b", b"$-100"], "ZRANGE", "z", 0, 0, "WITHSCORES")
        check(c, b":2", "ZREM", "z", "b", "b", "missing", "aa")
        check(c, b":2", "ZADD", "z", "-inf", b"\xff", "+Infinity", b"\0")
        error(c, "ZADD", "z", "INCR", "inf", b"\xff")
        check(c, [b"$\xff", b"$-inf", b"$a", b"$-1"], "ZRANGE", "z", 0, 1, "WITHSCORES")
        check(c, b"+OK", "SET", "s", "v", "EX", 60)
        check(c, [b"$v", None, None, b"$v", None], "mget", "s", "z", "missing", "s", "h")
        for args in [("GET", "h"), ("INCR", "z"), ("HGET", "s", "f"), ("HKEYS", "z"),
                     ("HSET", "z", "x", "y"), ("ZADD", "h", 1, "m"),
                     ("ZRANGE", "s", 0, 1), ("ZREM", "s", "m")]:
            check(c, wrong, *args)
        for args in [("HSET", "h", "field"), ("HGET", "h"), ("HKEYS",), ("MGET",),
                     ("ZADD", "z", 2), ("ZREM", "z"), ("ZRANGE", "z", "no", 1),
                     ("ZREVRANGE", "z", 0, -1, "bad")]:
            error(c, *args)
        check(c, b":1", "EXPIRE", "z", 60)
        check(c, b":0", "ZADD", "z", 3, "a")
        assert 0 < int(request(c, "PTTL", "z")[1:]) <= 60000
        check(c, b":5", "ZREM", "z", "c", "a", "", b"\xff", b"\0")
        check(c, b":-2", "TTL", "z")
        check(c, b"-ERR unknown command", "EXPRIRE", "h", 60)
        check(c, b":1", "EXPIRE", "h", 60)
        check(c, b":1", "HSET", "h", "another", "1")
        assert 0 < int(request(c, "TTL", "h")[1:]) <= 60
        check(c, b"+OK", "SET", "h", "string")
        check(c, b"$string", "GET", "h")
        check(c, b":-1", "TTL", "h")
        check(c, b"+OK", "SET", "s", LARGEST)
        # A single MGET can exceed the old per-client output buffer.
        c[0].sendall(frame("PING") + frame("MGET", *(["s"] * 15)) + frame("PING"))
        assert receive(c[1]) == b"+PONG"
        assert receive(c[1]) == [b"$" + LARGEST] * 15
        assert receive(c[1]) == b"+PONG"
        check(c, b":2", "DEL", "s", "h")
        check(c, b":1", "HSET", "h", "f", "old")
        error(c, "HSET", "h", "f", "new", "too_big", LARGEST)
        check(c, b"$old", "HGET", "h", "f")
        # A collection including its entry header can occupy exactly 64 KiB.
        check(c, b":0", "HSET", "h", "f", LARGEST[:-17])
        error(c, "HSET", "h", "f", LARGEST[:-16])
        check(c, b"$" + LARGEST[:-17], "HGET", "h", "f")
        check(c, b":1", "DEL", "h")
        check(c, b"+OK", "SET", "old", "value", "PX", 50)
        time.sleep(0.1)
        check(c, [None, None], "MGET", "old", "old")
        check(c, b":1", "HSET", "old", "field", "value")
        check(c, b":1", "EXPIRE", "old", 0)
        check(c, [], "HKEYS", "old")


def hashes(port):
    wrong = b"-WRONGTYPE Operation against a key holding the wrong kind of value"
    number = b"-ERR value is not an integer or out of range"
    overflow = b"-ERR increment or decrement would overflow"
    full = b"-ERR key or value too large"
    with connect(port) as c:
        # A profile with statistics.
        check(c, b":2", "HSET", "user:42", "name", "Ihor", "city", "Kyiv")
        check(c, b":1", "HINCRBY", "user:42", "visits", 1)
        check(c, [b"$Ihor", b"$1"], "HMGET", "user:42", "name", "visits")
        check(c, b":1", "HDEL", "user:42", "city")
        check(c, [b"$name", b"$Ihor", b"$visits", b"$1"], "HGETALL", "user:42")
        check(c, [b"$Ihor", b"$1"], "HVALS", "user:42")
        check(c, [b"$name", b"$visits"], "HKEYS", "user:42")
        check(c, b":2", "HLEN", "user:42")
        check(c, b":1", "HEXISTS", "user:42", "name")
        check(c, b":0", "HEXISTS", "user:42", "city")
        check(c, b":0", "HEXISTS", "user:42", "nam")
        check(c, b":0", "HSETNX", "user:42", "name", "lost")
        check(c, b":1", "HSETNX", "user:42", "city", "Lviv")
        check(c, [b"$Lviv", None, b"$Ihor", b"$Ihor"],
              "HMGET", "user:42", "city", "no", "name", "name")

        # Every change keeps the expiration, until the last field deletes the key.
        check(c, b":1", "EXPIRE", "user:42", 60)
        check(c, b":-4", "HINCRBY", "user:42", "visits", -5)
        check(c, b":1", "HSETNX", "user:42", "x", "")
        check(c, b":2", "HDEL", "user:42", "x", "city", "x", "no")
        assert 50 < int(request(c, "TTL", "user:42")[1:]) <= 60
        check(c, b":0", "HDEL", "user:42", "no")
        check(c, b":2", "HDEL", "user:42", "visits", "name")
        check(c, b"+none", "TYPE", "user:42")
        check(c, b":1", "HSETNX", "user:42", "f", 1)
        check(c, b":-1", "TTL", "user:42")
        check(c, b":1", "DEL", "user:42")

        long = bytes(range(256)) + b"!"  # longer than any key
        for key in ("no", long):
            for command, want in [(("HGETALL",), []), (("HVALS",), []), (("HLEN",), b":0"),
                                  (("HMGET", "a", "b"), [None, None]), (("HEXISTS", "a"), b":0"),
                                  (("HDEL", "a"), b":0")]:
                check(c, want, command[0], key, *command[1:])
        check(c, full, "HSETNX", long, "f", "v")
        check(c, full, "HINCRBY", long, "f", 1)
        check(c, b":0", "EXISTS", "no", long)
        check(c, b"+OK", "SET", "s", 5)
        check(c, b":1", "ZADD", "z", 1, "m")
        for key in ("s", "z"):
            for command in [("HGETALL",), ("HVALS",), ("HLEN",), ("HMGET", "m"), ("HEXISTS", "m"),
                            ("HDEL", "m"), ("HSETNX", "m", 1), ("HINCRBY", "m", 1)]:
                check(c, wrong, command[0], key, *command[1:])
        check(c, [b"$m", b"$1"], "ZRANGE", "z", 0, -1, "WITHSCORES")
        check(c, b":2", "DEL", "s", "z")
        # A key that expires between two commands has no entries left.
        check(c, b":1", "HSET", "h", "f", "v")
        check(c, b":1", "PEXPIRE", "h", 30)
        time.sleep(0.06)
        check(c, [None, None], "HMGET", "h", "f", "f")
        check(c, b":7", "HINCRBY", "h", "f", 7)
        check(c, b":-1", "TTL", "h")

        top, low = 2**63 - 1, -2**63
        for start, amount, result in [(0, top, top), (0, low, low), (top, low, -1), (low, top, -1),
                                      (top, 1, None), (low, -1, None), (low, low, None)]:
            check(c, b":0", "HSET", "h", "f", start)
            check(c, overflow if result is None else b":%d" % result, "HINCRBY", "h", "f", amount)
            check(c, b"$%d" % (start if result is None else result), "HGET", "h", "f")
        for bad in ("", "x", "1.0", "+1", "01", 2**63):
            check(c, number, "HINCRBY", "h", "f", bad)
            check(c, b":0", "HSET", "h", "f", bad)
            check(c, b"-ERR hash value is not an integer", "HINCRBY", "h", "f", 1)
        check(c, b":1", "DEL", "h")

        # 14 of the longest values in one reply, then a hash of exactly 64 KiB.
        check(c, b":1", "HSET", "h", "", LARGEST[:-16])
        check(c, [b"$" + LARGEST[:-16]] * 14, "HMGET", "h", *[""] * 14)
        check(c, [b"$", b"$" + LARGEST[:-16]], "HGETALL", "h")
        check(c, full, "HSETNX", "h", "x", "")
        check(c, b":1", "HLEN", "h")
        check(c, b":0", "HSET", "h", "", LARGEST[:-34])
        check(c, b":9", "HINCRBY", "h", "n", 9)
        check(c, full, "HINCRBY", "h", "n", 1)
        check(c, b":8", "HINCRBY", "h", "n", -1)
        check(c, [b"$", b"$" + LARGEST[:-34], b"$n", b"$8"], "HGETALL", "h")
        check(c, b":1", "DEL", "h")
        # As many fields as fit: the array has two elements for each.
        for i in range(0, 3000, 7):
            check(c, b":7", "HSET", "h", *(x for j in range(i, i + 7) for x in (j, "")))
        check(c, b":3003", "HLEN", "h")
        check(c, [x for i in range(3003) for x in (b"$%d" % i, b"$")], "HGETALL", "h")
        check(c, [b"$"] * 3003, "HVALS", "h")
        check(c, b":1", "DEL", "h")

        # Random changes against a dictionary, with values near the limit.
        rng, model, refused = random.Random(11), {}, 0
        for _ in range(4000):
            op = rng.choices(("HSET", "HSETNX", "HINCRBY", "HDEL", "HMGET", "HGETALL"),
                             (6, 2, 3, 1, 1, 1))[0]
            fields = [b"f%d" % rng.randrange(12) for _ in range(rng.randint(1, 4))]
            field, new = fields[0], dict(model)
            if op in ("HSET", "HSETNX"):
                value = rng.choice((b"%d" % rng.randrange(99), rng.randbytes(
                    rng.choice((0, 90, 5000, 9000, 30000)))))
                args, want = (field, value), b":%d" % (field not in model)
                if op == "HSET" or field not in model:
                    new[field] = value
            elif op == "HINCRBY":
                args, want = (field, 3), b"-ERR hash value is not an integer"
                if model.get(field, b"0").isdigit():
                    new[field] = b"%d" % (int(model.get(field, 0)) + 3)
                    want = b":" + new[field]
            elif op == "HDEL":
                args, want = fields, b":%d" % sum(new.pop(f, None) is not None for f in fields)
            elif op == "HMGET":
                args, want = fields, [b"$" + model[f] if f in model else None for f in fields]
            else:
                args, want = (), [b"$" + x for item in model.items() for x in item]
            if sum(16 + len(f) + len(v) for f, v in new.items()) > 65536:
                new, want, refused = model, full, refused + 1
            model = new
            check(c, want, op, "h", *args)
            check(c, b":%d" % len(model), "HLEN", "h")
        assert refused > 50, "the hash never reached its limit"
        check(c, b":%d" % bool(model), "DEL", "h")


def sorted_options(port):
    with connect(port) as c:
        check(c, b":0", "ZADD", "z", "XX", 1, "x")
        check(c, b":-2", "TTL", "z")
        check(c, b":2", "ZADD", "z", "NX", "1.25", "a", 9, "a", -10, "b")
        check(c, b":1", "ZADD", "z", "CH", "XX", "GT", 1, "a", -9, "b", 7, "c")
        check(c, b":0", "ZADD", "z", "CH", "LT", "1.25", "a", 2, "b")
        check(c, b"$10", "ZADD", "z", "INCR", "8.75", "a")
        check(c, b"$-1.125", "ZADD", "z", "INCR", "-11.125", "a")
        check(c, b"$0", "ZADD", "z", "INCR", "1.125", "a")
        check(c, None, "ZADD", "z", "XX", "INCR", 1, "c")
        check(c, None, "ZADD", "z", "INCR", "GT", -1, "a")
        check(c, b"$3", "ZADD", "z", "INCR", 3, "c")
        check(c, b":2", "ZADD", "z", 3, "d", "5.5", "e")
        check(c, [b"$b", b"$-9", b"$a", b"$0", b"$c", b"$3", b"$d", b"$3", b"$e", b"$5.5"],
              "ZRANGE", "z", 0, -1, "WITHSCORES")
        check(c, [b"$a", b"$c", b"$d"], "ZRANGE", "z", "(-9", 3, "BYSCORE")
        check(c, [b"$d", b"$3", b"$c", b"$3"], "ZRANGE", "z", "+inf", "(0",
              "BYSCORE", "REV", "LIMIT", 1, 2, "WITHSCORES")
        check(c, [], "ZRANGE", "z", "-inf", "+inf", "BYSCORE", "LIMIT", 99, -1)
        check(c, [], "ZRANGE", "z", 1, 2, "BYSCORE")
        check(c, b":1", "DEL", "z")
        check(c, b":4", "ZADD", "z", 1, "a", 1, "aa", 1, "b", 1, b"\xff")
        check(c, [b"$aa", b"$b"], "ZRANGE", "z", "(a", "[b", "BYLEX")
        check(c, [b"$b", b"$aa"], "ZRANGE", "z", "+", "-", "BYLEX", "REV", "LIMIT", 1, 2)
        check(c, b":1", "EXPIRE", "z", 900)
        syntax = b"-ERR syntax error"
        for a, b in [("NX", "XX"), ("GT", "LT"), ("NX", "GT"), ("NX", "LT")]:
            for left, right in [(a, b), (b, a)]:
                check(c, syntax, "ZADD", "z", left, right, 2, "a")
        check(c, syntax, "ZADD", "z", "INCR", 1, "a", 2, "b")
        check(c, None, "ZADD", "z", "GT", "INCR", 0, "a")
        for options in [("LIMIT", 0), ("LIMIT", 0, 1), ("BYSCORE", "BYLEX"),
                        ("BYSCORE", "BYSCORE"), ("REX",), ("BYSCOXE",), ("WITHSCOREx",)]:
            check(c, syntax, "ZRANGE", "z", 0, 1, *options)
        for options in [("BYLEX", "BYSCORE"), ("BYLEX", "WITHSCORES"), ("WITHSCORES", "BYLEX")]:
            check(c, syntax, "ZRANGE", "z", "-", "+", *options)
        for offset, count in [("x", 1), (0, "x"), (2**63, 1), (0, -2**63 - 1)]:
            check(c, b"-ERR value is not an integer or out of range", "ZRANGE", "z", 0, 1,
                  "BYSCORE", "LIMIT", offset, count)
        check(c, [], "ZRANGE", "z", 0, 1, "BYSCORE", "LIMIT", -1, 2)
        check(c, b"-ERR min or max is not a float", "ZRANGE", "z", "x", "y", "BYSCORE")
        check(c, syntax, "ZRANGE", "z", "a", "+", "BYLEX")
        # A bad second score must not commit the first pair or clear the TTL.
        for bad in ("1E-", "1e3x", "0.00000000000000001E+325", "50E-325"):
            check(c, b"-ERR value is not a valid float", "ZADD", "z", 2, "a", bad, "new")
        check(c, [b"$a", b"$1", b"$aa", b"$1", b"$b", b"$1", b"$\xff", b"$1"],
              "ZRANGE", "z", 0, -1, "WITHSCORES")
        assert 800 < int(request(c, "TTL", "z")[1:]) <= 900
        check(c, b":2", "ZADD", "z", "0.0000000000000001E+324", "maxexp", "5E-324", "minexp")
        check(c, b"$1" + b"0" * 308, "ZSCORE", "z", "maxexp")
        check(c, b"$0." + b"0" * 323 + b"5", "ZSCORE", "z", "minexp")
        check(c, b":1", "DEL", "z")


def rankings(port):
    wrong = b"-WRONGTYPE Operation against a key holding the wrong kind of value"
    bound, number = b"-ERR min or max is not a float", b"-ERR value is not an integer or out of range"
    with connect(port) as c:
        # A league of 1,000, where a position takes a few bytes instead of the whole list.
        for i in range(0, 1000, 5):
            pairs = [x for j in range(i, i + 5) for x in (j, "user:%04d" % j)]
            check(c, b":5", "ZADD", "league", *pairs)
        check(c, b":1000", "ZCARD", "league")
        for i in (0, 1, 499, 998, 999):
            check(c, b":%d" % i, "ZRANK", "league", "user:%04d" % i)
            check(c, b":%d" % (999 - i), "ZREVRANK", "league", "user:%04d" % i)
            check(c, b"$%d" % i, "ZSCORE", "league", "user:%04d" % i)
        check(c, b":101", "ZCOUNT", "league", 100, 200)
        check(c, b":99", "ZCOUNT", "league", "(100", "(200")
        check(c, b":1000", "ZCOUNT", "league", "-inf", "+inf")
        check(c, b"$1000.5", "ZINCRBY", "league", "1000.5", "user:0000")
        check(c, b":0", "ZREVRANK", "league", "user:0000")
        check(c, b":900", "ZREMRANGEBYRANK", "league", 0, -101)  # keep the best 100
        check(c, b":100", "ZCARD", "league")
        check(c, None, "ZRANK", "league", "user:0900")
        check(c, b":0", "ZRANK", "league", "user:0901")
        check(c, b":1", "EXPIRE", "league", 60)
        check(c, b":50", "ZREMRANGEBYSCORE", "league", "-inf", "(951")
        check(c, [b"$user:0951", b"$951"], "ZPOPMIN", "league")
        check(c, [b"$user:0000", b"$1000.5", b"$user:0999", b"$999"], "ZPOPMAX", "league", 2)
        assert 50 < int(request(c, "TTL", "league")[1:]) <= 60
        check(c, b":47", "ZCARD", "league")
        everyone = request(c, "ZRANGE", "league", 0, -1, "WITHSCORES")
        check(c, everyone, "ZPOPMIN", "league", 2**63 - 1)
        check(c, b"+none", "TYPE", "league")

        # Ties are in member order, and a range can empty the key.
        check(c, b":4", "ZADD", "z", 1, "b", 1, "a", 1, "", 2, "c")
        for member, rank in [("", 0), ("a", 1), ("b", 2), ("c", 3)]:
            check(c, b":%d" % rank, "ZRANK", "z", member)
            check(c, b":%d" % (3 - rank), "ZREVRANK", "z", member)
        check(c, [b"$c", b"$2", b"$b", b"$1"], "ZPOPMAX", "z", 2)
        check(c, [], "ZPOPMAX", "z", 0)
        check(c, b":1", "EXPIRE", "z", 60)
        check(c, b":0", "ZREMRANGEBYSCORE", "z", 2, 1)
        check(c, b":0", "ZREMRANGEBYRANK", "z", 2, 5)
        check(c, b":2", "ZREMRANGEBYSCORE", "z", 1, 1)
        check(c, b":0", "EXISTS", "z")
        check(c, b"$-2.5", "ZINCRBY", "z", "-2.5", "m")
        check(c, b":-1", "TTL", "z")
        check(c, b"$-2.5", "ZSCORE", "z", "m")
        check(c, None, "ZSCORE", "z", "n")
        for bad in ("", "x", "nx", "INCR", "1 "):  # never an option
            check(c, b"-ERR value is not a valid float", "ZINCRBY", "z", bad, "m")
        check(c, b"$inf", "ZINCRBY", "z", "inf", "m")
        error(c, "ZINCRBY", "z", "-inf", "m")
        check(c, b":1", "ZCOUNT", "z", "inf", "inf")
        check(c, [b"$m", b"$inf"], "ZPOPMAX", "z")

        long = bytes(range(256)) + b"!"  # longer than any key
        check(c, b"+OK", "SET", "s", "x")
        check(c, b":1", "HSET", "h", "m", 1)
        for command, want in [(("ZSCORE", "m"), None), (("ZCARD",), b":0"), (("ZRANK", "m"), None),
                              (("ZREVRANK", "m"), None), (("ZCOUNT", 0, 1), b":0"), (("ZPOPMIN",), []),
                              (("ZPOPMAX", 3), []), (("ZREMRANGEBYRANK", 0, -1), b":0"),
                              (("ZREMRANGEBYSCORE", 0, 1), b":0")]:
            for key in ("no", long):
                check(c, want, command[0], key, *command[1:])
            for key in ("s", "h"):
                check(c, wrong, command[0], key, *command[1:])
        check(c, wrong, "ZINCRBY", "h", 1, "m")
        check(c, b"-ERR key or value too large", "ZINCRBY", long, 1, "m")
        check(c, b":3", "ZADD", "z", 1, "a", 2, "b", 3, "c")
        for name in ("ZCOUNT", "ZREMRANGEBYSCORE"):
            for low, high in [("x", 1), (1, "x"), ("", 1), ("[1", 2), ("nan", 1)]:
                check(c, bound, name, "z", low, high)
        for low, high in [("x", 1), (0, "1.5"), (0, 2**63)]:
            check(c, number, "ZREMRANGEBYRANK", "z", low, high)
        for name in ("ZPOPMIN", "ZPOPMAX"):
            for count in (-1, "x", "1.5"):
                check(c, b"-ERR value is out of range, must be positive", name, "z", count)
            error(c, name, "z", 1, 2)
        for args in [("ZCOUNT", "z", 0), ("ZCOUNT", "z", 0, 1, 2), ("ZREMRANGEBYRANK", "z", 0),
                     ("ZREMRANGEBYRANK", "z", 0, 1, "REV"), ("ZREMRANGEBYSCORE", "z", 0, 1, 2),
                     ("ZRANK", "z", "a", "b"), ("ZSCORE", "z"), ("ZINCRBY", "z", 1)]:
            check(c, b"-ERR wrong number of arguments", *args)
        check(c, b":3", "ZCARD", "z")
        check(c, b":3", "DEL", "z", "s", "h")

        # Random queues against a model. Long members move the records, and the strings
        # around them show if a removal touches the wrong bytes.
        rng, model, strings = random.Random(13), {}, {}
        for step in range(5000):
            op = rng.choices(("ZADD", "ZINCRBY", "ZPOPMIN", "ZPOPMAX", "ZREMRANGEBYSCORE",
                              "ZREMRANGEBYRANK", "ZCOUNT", "ZRANK", "ZREVRANK", "SET"),
                             (40, 10, 5, 5, 2, 2, 5, 8, 8, 15))[0]
            order = sorted(model, key=lambda m: (model[m], m))
            n = rng.randrange(40)
            member = b"%d:" % n + bytes([n]) * (n * n * 2)
            low, high = rng.randint(-30, 30), rng.randint(-30, 30)
            hit = [m for m in order if low <= model[m] <= high]
            if op == "SET":
                key = "s%d" % rng.randrange(6)
                strings[key] = rng.randbytes(rng.choice((0, 60, 3000, 40000)))
                args, want, gone = (key, strings[key]), b"+OK", []
                check(c, want, op, *args)
                continue
            if op == "ZADD":
                args, want, gone = (low, member), b":%d" % (member not in model), []
                model[member] = low
            elif op == "ZINCRBY":
                model[member] = model.get(member, 0) + low
                args, want, gone = (low, member), b"$%d" % model[member], []
            elif op in ("ZPOPMIN", "ZPOPMAX"):
                count = rng.randint(0, 4)
                gone = (order[::-1] if op == "ZPOPMAX" else order)[:count]
                args, want = (count,), [b"$" + x for m in gone for x in (m, b"%d" % model[m])]
            elif op == "ZREMRANGEBYSCORE":
                args, want, gone = (low, high), b":%d" % len(hit), hit
            elif op == "ZREMRANGEBYRANK":
                first = rng.randrange(40)
                gone = order[first:first + 6]
                args, want = (first, first + 5), b":%d" % len(gone)
            elif op == "ZCOUNT":
                args, want, gone = (low, high), b":%d" % len(hit), []
            else:
                args, want, gone = (member,), None, []
                if member in model:
                    rank = order.index(member)
                    want = b":%d" % (rank if op == "ZRANK" else len(order) - 1 - rank)
            check(c, want, op, "z", *args)
            for m in gone:
                del model[m]
            if step % 10 == 0:
                order = sorted(model, key=lambda m: (model[m], m))
                check(c, [b"$" + x for m in order for x in (m, b"%d" % model[m])],
                      "ZRANGE", "z", 0, -1, "WITHSCORES")
                check(c, b":%d" % len(model), "ZCARD", "z")
                for key, value in strings.items():
                    check(c, b"$" + value, "GET", key)
        request(c, "DEL", "z", *strings)
