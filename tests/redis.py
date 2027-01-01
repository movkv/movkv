"""Compare MovKV with Redis and exercise redis-cli clients."""
import random
import socket
import subprocess
import tempfile
import time
from pathlib import Path

from common import check, connect, frame, hello_id, receive, request, scan


def cli(port):
    for args, result in [(("PING",), "PONG"), (("SET", "demo", "9"), "OK"),
                         (("INCR", "demo"), "10"), (("GET", "demo"), "10"),
                         (("-3", "GET", "demo"), "10")]:
        out = subprocess.check_output(
            ["redis-cli", "-h", "127.0.0.1", "-p", str(port), "--raw", *args],
            text=True, timeout=5)
        assert out.strip() == result, (args, out)
    print("redis-cli OK")


def tools(port):
    # The analysis modes of redis-cli must run to the end and find every key.
    with connect(port) as c:
        for db in (0, 3, 15):
            check(c, b"+OK", "SELECT", db)
            for key in scan(c, "COUNT", 1000):
                check(c, b":1", "DEL", key)
        check(c, b"+OK", "SELECT", 0)
        check(c, b"+OK", "MSET", "small", 1, "large", "x" * 500)
        check(c, b":2", "HSET", "profile", "name", "Ada", "city", "Kyiv")
        check(c, b":3", "ZADD", "league", 1, "a", 2, "b", 3, "c")
        check(c, b":4", "SADD", "online", 1, 2, 3, 4)
        check(c, b":5", "RPUSH", "jobs", 1, 2, 3, 2, 1)
    for mode, *found in [("--scan", "small", "large", "profile", "league", "online", "jobs"),
                         ("--bigkeys", '"large" has 500 bytes', '"profile" has 2 fields',
                          '"league" has 3 members', '"online" has 4 members', '"jobs" has 5 items',
                          "Sampled 6 keys"),
                         ("--memkeys", '"large" has 520 bytes', '"profile" has 64 bytes', "Sampled 6 keys"),
                         ("--keystats",)]:
        result = subprocess.run(["redis-cli", "-p", str(port), mode], timeout=20, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        assert result.returncode == 0 and "Warning" not in result.stdout, (mode, result.stdout)
        for text in found:
            assert text in result.stdout, (mode, text, result.stdout)
        if mode == "--keystats":
            # Redis 8.6 prints a table and 8.8 also describes keys in prose.
            rows = [" ".join(line.split()) for line in result.stdout.splitlines()]
            assert any('"large" is 520B' in row or row.endswith('520B string "large"')
                       for row in rows), result.stdout
            assert (any('"league" has 3 members' in row for row in rows) or
                    (any(row.endswith('72B zset "league"') for row in rows) and
                     any(row.startswith("zset 1 ") and " 3 members " in row for row in rows))), result.stdout
    print("redis-cli tools OK")


def compare_redis(port):
    commands = [
        ("PING",), ("PiNg", "test"), ("GET", "ref"), ("TTL", "ref"),
        ("SET", "ref", -2), ("INCR", "ref"), ("INCR", "ref"), ("GET", "ref"),
        ("EXPIRE", "ref", 500), ("PERSIST", "ref"), ("PTTL", "ref"),
        ("SET", "ref", -2**63), ("INCR", "ref"), ("GET", "ref"),
        ("SET", "ref", 2**63 - 1), ("INCR", "ref"), ("GET", "ref"),
        ("SET", "ref", "00"), ("INCR", "ref"), ("GET", "ref"),
        ("SET", "a\x00b", "v\r\n"), ("GET", "a\x00b"),
        ("DEL", "ref", "a\x00b", "ref"), ("EXPIRE", "ref", 0),
        ("SET", "s", "v", "EX", 60), ("HGET", "h", "x"), ("HKEYS", "h"),
        ("HSET", "h", "x", "1", "a", "2", "x", "3"), ("HGET", "h", "x"),
        ("HSET", "h", "a", b"\x00"), ("HKEYS", "h"), ("GET", "h"),
        ("ZADD", "z", 1, "x", "1.5", "a", 1, "b"), ("ZADD", "z", "NX", 0, "x"),
        ("ZADD", "z", "XX", "CH", 2, "a"), ("ZADD", "z", "INCR", "-0.5", "x"),
        ("ZADD", "z", "GT", 0, "a"), ("ZRANGE", "z", 0, -1, "WITHSCORES"),
        ("ZREVRANGE", "z", -2, -1), ("ZRANGE", "z", 0, 3, "BYSCORE", "LIMIT", 1, 2),
        ("ZRANGE", "z", 0, -1, "REV"), ("MGET", "s", "h", "z", "s", "missing"),
        ("ZREM", "z", "a", "a", "missing"), ("ZREM", "z", "x", "b"),
        ("TTL", "z"), ("SELECT", 9), ("MGET", "s", "h", "z"),
        ("SET", "s", "nine"), ("SELECT", "x"), ("GET", "s"), ("SELECT", 0), ("GET", "s"),
        ("SELECT", 9), ("DEL", "s", "h"), ("SELECT", 0), ("DEL", "s", "h", "z"),
    ]

    def random_string_command(rng):
        key = lambda: rng.choice(("a", "b", "c", "d"))
        value = lambda: rng.choice((rng.randrange(-99, 99), "x" * rng.randrange(40), 2**63 - 9))
        ttl = lambda: (rng.choice(("EX", "px", "Px", "eX")),
                       *rng.choice([(90000,)] * 9 + [(0,), (-7,), ("x",), ()]))
        flag = lambda: (rng.choice(("NX", "XX", "nx", "xX", "KEEPTTL", "keepttl")),)
        options = lambda: [x for _ in range(rng.choice((0, 0, 1, 1, 2, 3)))
                           for x in rng.choice((ttl, flag))()]
        amount = lambda: rng.choice((rng.randrange(-99, 99), 2**63 - 1, -2**63 + 1, "1.5"))
        return rng.choice([
            lambda: ("SET", key(), value(), *options()), lambda: ("SET", key(), value(), *options()),
            lambda: ("GETEX", key(), *options()), lambda: ("GETDEL", key()),
            lambda: ("INCRBY", key(), amount()), lambda: ("DECRBY", key(), amount()),
            lambda: ("INCR", key()), lambda: ("DECR", key()), lambda: ("STRLEN", key()),
            lambda: ("TYPE", key()), lambda: ("EXISTS", key(), key(), key()),
            lambda: ("MSET", *(x for _ in range(rng.randint(1, 4)) for x in (key(), value()))),
            lambda: ("HSET", key(), "f", "v"), lambda: ("DEL", key()), lambda: ("DBSIZE",),
            # Shows whether there was a TTL, without comparing clocks.
            lambda: ("PERSIST", key()), lambda: ("PEXPIRE", key(), rng.choice((90000, 0, -1, "x"))),
            lambda: ("MGET", "a", "b", "c", "d"),
        ])()

    def random_hash_command(rng):
        # Few enough small fields for Redis to keep their order.
        key = lambda: rng.choice(("a", "b", "c", "d"))
        field = lambda: rng.choice(("", "f", "g", "name", "visits", 7))
        value = lambda: rng.choice((rng.randrange(-99, 99), "x" * rng.randrange(40), "00", 2**63 - 9))
        some = lambda make: [x for _ in range(rng.randint(1, 5)) for x in make()]
        return rng.choice([
            lambda: ("HSET", key(), *some(lambda: (field(), value()))),
            lambda: ("HSETNX", key(), field(), value()), lambda: ("HDEL", key(), *some(lambda: (field(),))),
            lambda: ("HMGET", key(), *some(lambda: (field(),))), lambda: ("HGETALL", key()),
            lambda: ("HINCRBY", key(), field(), rng.choice((1, -20, 2**63 - 1, -2**63, "x"))),
            lambda: ("HINCRBY", key(), field(), rng.randrange(-9, 9)), lambda: ("HGET", key(), field()),
            lambda: ("HEXISTS", key(), field()), lambda: ("HLEN", key()), lambda: ("HVALS", key()),
            lambda: ("HKEYS", key()), lambda: ("TYPE", key()), lambda: ("PERSIST", key()),
            lambda: ("EXPIRE", key(), 900), lambda: rng.choice((("SET", key(), 1), ("DEL", key()))),
        ])()

    def random_set_command(rng):
        key = lambda: rng.choice(("a", "b", "c", "d"))
        member = lambda: rng.choice(("", "a", "b", "long" * 9, b"\0", 1, 2, -3))
        some = lambda: [member() for _ in range(rng.randint(1, 5))]
        return rng.choice([
            lambda: ("SADD", key(), *some()), lambda: ("SADD", key(), *some()),
            lambda: ("SREM", key(), *some()), lambda: ("SISMEMBER", key(), member()),
            lambda: ("SMEMBERS", key()), lambda: ("SCARD", key()), lambda: ("TYPE", key()),
            # Only what does not depend on chance: no member, or all of them.
            lambda: ("SPOP", key(), rng.choice((0, 99, -1, "x"))),
            lambda: ("PERSIST", key()), lambda: ("EXPIRE", key(), 900),
            lambda: rng.choice((("SET", key(), 1), ("HSET", key(), "a", ""), ("DEL", key()))),
        ])()

    def random_list_command(rng):
        key = lambda: rng.choice(("a", "b", "c", "d"))
        some = lambda: [rng.choice(("", "a", "long" * 9, b"\0", rng.randrange(99)))
                        for _ in range(rng.randint(1, 5))]
        place = lambda: rng.choice((0, -1, rng.randint(-9, 9), rng.randint(-9, 9)))
        push, pop = (lambda end=end: rng.choice("LR") + end for end in ("PUSH", "POP"))
        return rng.choice([
            lambda: (push(), key(), *some()), lambda: (push(), key(), *some()),
            lambda: (pop(), key()), lambda: (pop(), key(), rng.choice((0, 1, 2, 5, 99, -1, "x"))),
            lambda: ("LRANGE", key(), place(), place()), lambda: ("LTRIM", key(), place(), place()),
            lambda: ("LLEN", key()), lambda: ("TYPE", key()),
            lambda: ("PERSIST", key()), lambda: ("EXPIRE", key(), 900),
            lambda: rng.choice((("SET", key(), 1), ("SADD", key(), "a"), ("DEL", key()),
                                ("LRANGE", key(), "x", 1), ("LTRIM", key(), 0, "x"))),
        ])()

    def random_sorted_set_command(rng):
        key = lambda: rng.choice(("a", "b", "c", "d"))
        member = lambda: rng.choice(("", "a", "aa", "b", "B", b"\xff", b"\0", "long" * 9, 7))
        score = lambda: rng.randrange(-20, 20) / 4  # exact in both servers
        some = lambda make: [x for _ in range(rng.randint(1, 5)) for x in make()]
        rank = lambda: rng.randrange(-7, 7)
        bound = lambda: rng.choice(("%s", "%s", "(%s")) % rng.choice((score(), score(), "-inf", "+inf"))
        return rng.choice([
            *[lambda: ("ZADD", key(), *some(lambda: (score(), member())))] * 4,
            lambda: ("ZINCRBY", key(), score(), member()), lambda: ("ZINCRBY", key(), score(), member()),
            lambda: ("ZSCORE", key(), member()), lambda: ("ZCARD", key()),
            lambda: ("ZRANK", key(), member()), lambda: ("ZREVRANK", key(), member()),
            lambda: ("ZCOUNT", key(), bound(), bound()), lambda: ("ZCOUNT", key(), bound(), "x"),
            lambda: ("ZREMRANGEBYSCORE", key(), bound(), bound()),
            lambda: ("ZREMRANGEBYRANK", key(), rank(), rank()),
            lambda: (rng.choice(("ZPOPMIN", "ZPOPMAX")), key()),
            lambda: (rng.choice(("ZPOPMIN", "ZPOPMAX")), key(), rng.choice((0, 1, 2, 3, 9, -1, "x"))),
            lambda: ("ZRANGE", key(), 0, -1, "WITHSCORES"), lambda: ("ZREVRANGE", key(), rank(), rank()),
            lambda: ("ZRANGE", key(), bound(), bound(), "BYSCORE"), lambda: ("TYPE", key()),
            lambda: ("ZREM", key(), member()), lambda: ("PERSIST", key()), lambda: ("EXPIRE", key(), 900),
            lambda: rng.choice((("SET", key(), 1), ("HSET", key(), "a", 1), ("DEL", key()))),
            lambda: ("DEL", key()),
        ])()

    def compare_commands(c, ref):
        for command in commands:
            check(c, request(ref, *command), *command)
        rng = random.Random(3)
        for key in scan(c, "COUNT", 1000):
            check(c, b":1", "DEL", key)
        for make in (random_string_command, random_hash_command,
                     random_set_command, random_list_command,
                     random_sorted_set_command):
            for _ in range(100):  # in pipelines, to save round trips
                batch = [make(rng) for _ in range(200)]
                for conn, _ in (ref, c):
                    conn.sendall(b"".join(frame(*command) for command in batch))
                for command in batch:
                    want, got = receive(ref[1]), receive(c[1])
                    if command[0] in ("SMEMBERS", "SPOP") and type(got) is type(want) is list:
                        want, got = sorted(want), sorted(got)  # sets have no order
                    assert got == want, (command, want, got)
        check(c, request(ref, "DEL", "a", "b", "c", "d"), "DEL", "a", "b", "c", "d")

    with tempfile.TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "ref.sock")
        process = subprocess.Popen(
            ["redis-server", "--port", "0", "--unixsocket", path, "--dir", tmp,
             "--save", "", "--appendonly", "no"], stdout=subprocess.DEVNULL)
        try:
            with socket.socket(socket.AF_UNIX) as sock:
                sock.settimeout(4)
                for attempt in range(100):
                    try:
                        sock.connect(path)
                        break
                    except OSError:
                        if attempt == 99:
                            raise
                        time.sleep(0.02)
                with sock.makefile("rb") as stream, connect(port) as c:
                    ref = sock, stream
                    for proto in (2, 3):
                        hello_id(request(c, "HELLO", proto), proto)
                        handshake = request(ref, "HELLO", proto)
                        assert isinstance(handshake, list if proto == 2 else dict), handshake
                        compare_commands(c, ref)
                    rng = random.Random(3)
                    # Random patterns over a small alphabet hit every glob rule.
                    words = {"".join(rng.choices("abcd*?[]^-\\", k=rng.randint(1, 5)))
                             for _ in range(400)}
                    for word in words:
                        check(c, request(ref, "SET", word, 1), "SET", word, 1)
                    for _ in range(1500):
                        pattern = "".join(rng.choices("abcd***??[[]]^--\\", k=rng.randint(1, 9)))
                        want, got = (sorted(scan(db, "MATCH", pattern, "COUNT", 1000))
                                     for db in (ref, c))
                        assert got == want, (pattern, want, got)
                    check(c, request(ref, "DEL", *list(words)[:14]), "DEL", *list(words)[:14])
                    for word in list(words)[14:]:
                        check(c, b":1", "DEL", word)
        finally:
            process.terminate()
            process.wait(timeout=5)
    print(f"{len(commands)} replies and 100000 random commands per protocol, plus 1500 patterns "
          "match redis-server")
