"""Hashes, sets, lists and sorted sets."""
import random
import time

from common import LARGEST, check, connect, error, frame, receive, request, scan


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

        # Short comparisons must ignore the value bytes following the name.
        # Longer names can agree in the first word and differ only at the end.
        for n in range(17):
            prefix = b"\0" * n
            a, b = prefix + b"\x80", prefix + b"\xff"
            check(c, b":2", "HSET", "h", a, "a", b, "b")
            check(c, [b"$b", None, b"$a"], "HMGET", "h", b, prefix + b"\0", a)
        check(c, b":34", "HLEN", "h")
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


def sets(port):
    wrong = b"-WRONGTYPE Operation against a key holding the wrong kind of value"
    full = b"-ERR key or value too large"
    with connect(port) as c:
        # Who is online.
        check(c, b":2", "SADD", "online", "user:1", "user:2")
        check(c, b":1", "SREM", "online", "user:1")
        check(c, b":1", "SISMEMBER", "online", "user:2")
        check(c, b":0", "SISMEMBER", "online", "user:1")
        check(c, [b"$user:2"], "SMEMBERS", "online")
        check(c, b":1", "SCARD", "online")
        check(c, b"+set", "TYPE", "online")
        check(c, b"$user:2", "SPOP", "online")
        check(c, None, "SPOP", "online")
        check(c, b"+none", "TYPE", "online")

        # Changes keep the expiration, until the last member deletes the key.
        check(c, b":4", "sAdd", "s", "a", "b", "a", "", b"\0\xff", "b")
        check(c, [b"$a", b"$b", b"$", b"$\0\xff"], "SMEMBERS", "s")
        check(c, b":0", "SADD", "s", "", "a")
        check(c, b":1", "EXPIRE", "s", 60)
        check(c, b":1", "SADD", "s", "a", "c")
        check(c, b":2", "SREM", "s", "b", "no", "b", "")
        check(c, b":0", "SREM", "s", "no")
        popped = request(c, "SPOP", "s", 1)
        assert len(popped) == 1 and popped[0] in (b"$a", b"$c", b"$\0\xff")
        assert 50 < int(request(c, "TTL", "s")[1:]) <= 60
        left = request(c, "SMEMBERS", "s")
        assert sorted(left + popped) == [b"$\0\xff", b"$a", b"$c"]
        check(c, [], "SPOP", "s", 0)
        check(c, b":2", "SREM", "s", *(m[1:] for m in left))
        check(c, b":0", "EXISTS", "s")
        check(c, b":1", "SADD", "s", "a")
        check(c, b":-1", "TTL", "s")
        check(c, [b"$a"], "SPOP", "s", 2**63 - 1)

        long = bytes(range(256)) + b"!"  # longer than any key
        for key in ("no", long):
            for command, want in [(("SMEMBERS",), []), (("SCARD",), b":0"), (("SISMEMBER", "a"), b":0"),
                                  (("SREM", "a"), b":0"), (("SPOP",), None), (("SPOP", 3), [])]:
                check(c, want, command[0], key, *command[1:])
        check(c, full, "SADD", long, "a")
        check(c, b"+OK", "SET", "string", "x")
        check(c, b":1", "HSET", "hash", "a", "")
        check(c, b":1", "ZADD", "zset", 1, "a")
        check(c, b":1", "SADD", "s", "a")
        for key in ("string", "hash", "zset"):
            for command in [("SADD", "b"), ("SREM", "a"), ("SMEMBERS",), ("SCARD",), ("SISMEMBER", "a"),
                            ("SPOP",), ("SPOP", 0), ("SPOP", 2)]:
                check(c, wrong, command[0], key, *command[1:])
        for args in [("GET",), ("INCR",), ("STRLEN",), ("GETDEL",), ("HGET", "a"), ("HSET", "a", 1),
                     ("HDEL", "a"), ("HGETALL",), ("HLEN",), ("ZADD", 1, "a"), ("ZSCORE", "a"),
                     ("ZPOPMIN",), ("ZRANGE", 0, -1)]:
            check(c, wrong, args[0], "s", *args[1:])
        assert scan(c, "TYPE", "set") == scan(c, "TYPE", "SeT") == [b"s"]
        assert b"s" not in scan(c, "TYPE", "hash") + scan(c, "TYPE", "sex") + scan(c, "TYPE", "sett")
        for count in (-1, "x", "", 2**63):
            check(c, b"-ERR value is out of range, must be positive", "SPOP", "s", count)
        check(c, b"-ERR syntax error", "SPOP", "s", 1, 2)
        for args in [("SADD", "s"), ("SREM", "s"), ("SMEMBERS", "s", "a"), ("SISMEMBER", "s"),
                     ("SISMEMBER", "s", "a", "b"), ("SCARD",), ("SPOP",)]:
            check(c, b"-ERR wrong number of arguments", *args)
        check(c, [b"$a"], "SMEMBERS", "s")
        check(c, b":4", "DEL", "string", "hash", "zset", "s")

        # One member of exactly 64 KiB, with its header. Popping must copy it, because
        # the next command reuses its memory.
        check(c, full, "SADD", "s", LARGEST[:-15])
        check(c, b":1", "SADD", "s", LARGEST[:-16])
        check(c, full, "SADD", "s", "x")
        c[0].sendall(frame("SPOP", "s") + frame("SADD", "s", b"z" * 65520) + frame("SPOP", "s", 1))
        assert [receive(c[1]) for _ in range(3)] == [b"$" + LARGEST[:-16], b":1", [b"$" + b"z" * 65520]]

        # As many short members as fit, popped in parts.
        every = {b"$%d" % i for i in range(3200)}
        for i in range(0, 3200, 10):
            check(c, b":10", "SADD", "s", *range(i, i + 10))
        assert set(request(c, "SMEMBERS", "s")) == every
        seen = []
        for count in (1, 7, 1500, 0, 1000, 5000):
            part = request(c, "SPOP", "s", count)
            assert len(part) == min(count, 3200 - len(seen))
            seen += part
            check(c, b":%d" % (3200 - len(seen)), "SCARD", "s")
        assert len(seen) == 3200 and set(seen) == every
        assert seen[:3] != [b"$0", b"$1", b"$2"]

        # Every member is equally likely. 1,500 draws make 150 for each, and the limits are
        # more than six standard deviations away.
        for count in ((), (3,)):
            drawn = []
            requests = (frame("SADD", "s", *range(10)) + frame("SPOP", "s", *count)) * 1500
            c[0].sendall(requests + frame("DEL", "s"))
            for _ in range(1500):
                receive(c[1])
                reply = receive(c[1])
                drawn += reply if count else [reply]
            check_all = {m: drawn.count(m) for m in set(drawn)}
            want = len(drawn) / 10
            assert len(check_all) == 10 and all(want * 0.5 < n < want * 1.5 for n in check_all.values()), check_all
            assert receive(c[1]) == b":1"

        # Random changes against a model, with strings around to show misplaced bytes.
        rng, model, strings, refused = random.Random(29), set(), {}, 0
        for step in range(4000):
            op = rng.choices(("SADD", "SREM", "SPOP", "SISMEMBER", "SCARD", "SET"), (9, 3, 1, 2, 1, 3))[0]
            some = [b"%d:" % n + bytes([n]) * (n * n * 3) for n in rng.choices(range(50), k=rng.randint(1, 5))]
            if op == "SET":
                key = "str%d" % rng.randrange(5)
                strings[key] = rng.randbytes(rng.choice((0, 60, 3000, 40000)))
                check(c, b"+OK", "SET", key, strings[key])
            elif op == "SADD":
                new = model | set(some)
                if sum(16 + len(m) for m in new) > 65536:
                    new, want, refused = model, full, refused + 1
                else:
                    want = b":%d" % (len(new) - len(model))
                check(c, want, "SADD", "s", *some)
                model = new
            elif op == "SREM":
                check(c, b":%d" % len(model & set(some)), "SREM", "s", *some)
                model = model - set(some)
            elif op == "SPOP":
                count = rng.randint(0, 6)
                gone = {m[1:] for m in request(c, "SPOP", "s", count)}
                assert gone <= model and len(gone) == min(count, len(model))
                model = model - gone
            elif op == "SCARD":
                check(c, b":%d" % len(model), "SCARD", "s")
            else:
                check(c, b":%d" % (some[0] in model), "SISMEMBER", "s", some[0])
            if step % 20 == 0:
                assert sorted(request(c, "SMEMBERS", "s")) == sorted(b"$" + m for m in model)
                for key, value in strings.items():
                    check(c, b"$" + value, "GET", key)
        assert refused > 50, "the set never reached its limit"
        request(c, "DEL", "s", *strings)


def lists(port):
    wrong = b"-WRONGTYPE Operation against a key holding the wrong kind of value"
    full, number = b"-ERR key or value too large", b"-ERR value is not an integer or out of range"
    with connect(port) as c:
        # A queue: the first job in is the first one out.
        check(c, b":1", "RPUSH", "jobs", "job:1")
        check(c, b":3", "RPUSH", "jobs", "job:2", "job:3")
        check(c, b"+list", "TYPE", "jobs")
        check(c, b"$job:1", "LPOP", "jobs")
        check(c, [b"$job:2", b"$job:3"], "LRANGE", "jobs", 0, -1)
        check(c, [b"$job:2", b"$job:3"], "LPOP", "jobs", 10)
        check(c, None, "LPOP", "jobs")
        check(c, b"+none", "TYPE", "jobs")
        # The latest events: push to the front and keep three.
        for i in range(6):
            check(c, b":%d" % min(i + 1, 4), "LPUSH", "events", i)
            check(c, b"+OK", "LTRIM", "events", 0, 2)
        check(c, [b"$5", b"$4", b"$3"], "LRANGE", "events", 0, 9)
        check(c, b":1", "DEL", "events")

        # Elements can repeat, be empty or hold any bytes. Changes keep the
        # expiration, until the last element deletes the key.
        check(c, b":4", "lPush", "l", "a", "", b"\0\xff", "a")
        check(c, b":1", "EXPIRE", "l", 60)
        check(c, b":6", "RPUSH", "l", "b", "a")
        check(c, [b"$a", b"$\0\xff", b"$", b"$a", b"$b", b"$a"], "LRANGE", "l", 0, -1)
        check(c, b":6", "LLEN", "l")
        check(c, [b"$a", b"$b"], "RPOP", "l", 2)
        check(c, b"$a", "RPOP", "l")
        check(c, [b"$a"], "LPOP", "l", 1)
        check(c, [], "LPOP", "l", 0)
        check(c, [], "RPOP", "l", 0)
        check(c, b"+OK", "LTRIM", "l", 0, 0)
        assert 50 < int(request(c, "TTL", "l")[1:]) <= 60
        check(c, [b"$\0\xff"], "RPOP", "l", 2**63 - 1)
        check(c, b":0", "EXISTS", "l")
        check(c, b":1", "RPUSH", "l", "a")
        check(c, b":-1", "TTL", "l")

        # Ranges that reach past either end, and trims that leave nothing.
        for start, stop in [(0, -1), (1, 3), (-3, -2), (-99, 99), (2, 2), (3, 2), (5, 9), (-1, 0),
                            (0, -6), (-2**63, 2**63 - 1), (2**63 - 1, -2**63)]:
            check(c, b"+OK", "LTRIM", "l", 1, 0)
            check(c, b":0", "EXISTS", "l")
            check(c, b":5", "RPUSH", "l", *"abcde")
            first, last = (max(i + 5, 0) if i < 0 else i for i in (start, stop))
            want = [] if stop < -5 else [b"$" + x.encode() for x in "abcde"[first:last + 1]]
            check(c, want, "LRANGE", "l", start, stop)
            check(c, b"+OK", "LTRIM", "l", start, stop)
            check(c, want, "LRANGE", "l", 0, -1)
            check(c, b":%d" % bool(want), "EXISTS", "l")

        long = bytes(range(256)) + b"!"  # longer than any key
        for key in ("no", long):
            for command, want in [(("LRANGE", 0, -1), []), (("LLEN",), b":0"), (("LTRIM", 0, 1), b"+OK"),
                                  (("LPOP",), None), (("RPOP",), None), (("LPOP", 3), b"*-1"),
                                  (("RPOP", 0), b"*-1")]:
                check(c, want, command[0], key, *command[1:])
        check(c, full, "LPUSH", long, "a")
        check(c, full, "RPUSH", long, "a")
        check(c, b"+OK", "SET", "string", "x")
        check(c, b":1", "HSET", "hash", "a", "")
        check(c, b":1", "ZADD", "zset", 1, "a")
        check(c, b":1", "SADD", "set", "a")
        check(c, b"+OK", "LTRIM", "l", 1, 0)
        check(c, b":1", "RPUSH", "l", "a")
        for key in ("string", "hash", "zset", "set"):
            for command in [("LPUSH", "b"), ("RPUSH", "a"), ("LRANGE", 0, -1), ("LLEN",), ("LTRIM", 1, 0),
                            ("LPOP",), ("RPOP", 0), ("LPOP", 2)]:
                check(c, wrong, command[0], key, *command[1:])
        for args in [("GET",), ("INCR",), ("STRLEN",), ("GETDEL",), ("HGET", "a"), ("HSET", "a", 1),
                     ("HGETALL",), ("SADD", "a"), ("SREM", "a"), ("SMEMBERS",), ("SCARD",), ("SPOP",),
                     ("ZADD", 1, "a"), ("ZPOPMIN",), ("ZRANGE", 0, -1)]:
            check(c, wrong, args[0], "l", *args[1:])
        assert scan(c, "TYPE", "list") == scan(c, "TYPE", "LiSt") == [b"l"]
        assert b"l" not in scan(c, "TYPE", "set") + scan(c, "TYPE", "zset") + scan(c, "TYPE", "lisp")
        for name in ("LPOP", "RPOP"):
            for count in (-1, "x", "", 2**63):
                check(c, b"-ERR value is out of range, must be positive", name, "l", count)
        for name in ("LRANGE", "LTRIM"):
            for bounds in [("x", 1), (0, ""), (0, 2**63), ("(1", 2)]:
                for key in ("l", "no", "string"):
                    check(c, number, name, key, *bounds)
        for args in [("LPUSH", "l"), ("RPUSH", "l"), ("LPOP",), ("LPOP", "l", 1, 2), ("RPOP", "l", 1, 2),
                     ("LLEN",), ("LLEN", "l", 1), ("LRANGE", "l", 0), ("LRANGE", "l", 0, -1, "REV"),
                     ("LTRIM", "l", 0), ("LTRIM", "l", 0, 1, 2)]:
            check(c, b"-ERR wrong number of arguments", *args)
        check(c, [b"$a"], "LRANGE", "l", 0, -1)
        check(c, b":5", "DEL", "string", "hash", "zset", "set", "l")

        # One element of exactly 64 KiB, with its header. Popping must copy it, because
        # the next command reuses its memory.
        for push, pop in (("LPUSH", "RPOP"), ("RPUSH", "LPOP")):
            check(c, full, push, "l", LARGEST[:-15])
            check(c, b":1", push, "l", LARGEST[:-16])
            check(c, full, push, "l", "")
            c[0].sendall(frame(pop, "l") + frame(push, "l", b"z" * 65520) + frame(pop, "l", 1))
            assert [receive(c[1]) for _ in range(3)] == [b"$" + LARGEST[:-16], b":1", [b"$" + b"z" * 65520]]

        # As many short elements as fit go through a queue in order.
        every = [b"$%d" % i for i in range(3200)]
        for i in range(0, 3200, 10):
            check(c, b":%d" % (i + 10), "RPUSH", "l", *range(i, i + 10))
        check(c, every, "LRANGE", "l", 0, -1)
        check(c, every[:7], "LPOP", "l", 7)
        check(c, every[:-6:-1], "RPOP", "l", 5)
        check(c, b"+OK", "LTRIM", "l", 1000, -1001)
        check(c, every[1007:-1005], "LRANGE", "l", 0, -1)
        check(c, every[1007:-1005], "LPOP", "l", 5000)
        check(c, b":0", "EXISTS", "l")

        # Random changes against a model, with strings around to show misplaced bytes.
        rng, model, strings, refused = random.Random(31), [], {}, 0
        for step in range(5000):
            op = rng.choices(("LPUSH", "RPUSH", "LPOP", "RPOP", "LTRIM", "LRANGE", "LLEN", "SET"),
                             (6, 6, 3, 3, 0.3, 2, 1, 3))[0]
            a, b = (rng.randint(-len(model) - 2, len(model) + 2) for _ in range(2))
            part = [x for i, x in enumerate(model) if (a + len(model) if a < 0 else a) <= i
                    <= (b + len(model) if b < 0 else b)]
            if op == "SET":
                key = "str%d" % rng.randrange(5)
                strings[key] = rng.randbytes(rng.choice((0, 60, 3000, 40000)))
                check(c, b"+OK", "SET", key, strings[key])
            elif op.endswith("PUSH"):
                some = [rng.randbytes(rng.choice((0, 1, 9, 300, 5000))) for _ in range(rng.randint(1, 5))]
                new = some[::-1] + model if op == "LPUSH" else model + some
                if sum(16 + len(x) for x in new) > 65536:
                    new, want, refused = model, full, refused + 1
                else:
                    want = b":%d" % len(new)
                check(c, want, op, "l", *some)
                model = new
            elif op.endswith("POP"):
                count = rng.randint(0, 6)
                gone = model[:count] if op == "LPOP" else model[::-1][:count]
                check(c, [b"$" + x for x in gone] if model else b"*-1", op, "l", count)
                model = model[len(gone):] if op == "LPOP" else model[:len(model) - len(gone)]
            elif op == "LTRIM":
                check(c, b"+OK", op, "l", a, b)
                model = part
            elif op == "LRANGE":
                check(c, [b"$" + x for x in part], op, "l", a, b)
            else:
                check(c, b":%d" % len(model), op, "l")
            if step % 20 == 0:
                check(c, [b"$" + x for x in model], "LRANGE", "l", 0, -1)
                for key, value in strings.items():
                    check(c, b"$" + value, "GET", key)
        assert refused > 50, "the list never reached its limit"
        request(c, "DEL", "l", *strings)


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
