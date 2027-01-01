"""Store capacity, compaction and allocator stress."""
import random
import threading
import time

from common import (LARGEST, LIMIT, MEMORY_MAX, REQUEST, check, connect, frame, receive, report,
                    request, scan)


def compaction(port):
    # Start with an 8-byte hole. Moving the first block requires a forward
    # overlapping copy. Deleting the middle third crosses the compaction
    # threshold, then resize and reuse slots on both sides of the scan.
    with connect(port) as c:
        check(c, b"+OK", "SET", "", "")
        model = {i: bytes([i]) * (16384 + i) for i in range(192)}
        for key, value in model.items():
            check(c, b"+OK", "SET", key, value)
        check(c, b":1", "DEL", "")
        for key in range(64, 132):
            del model[key]
        c[0].sendall(b"".join(frame("DEL", i) for i in range(64, 132)))
        for _ in range(64, 132):
            assert receive(c[1]) == b":1"
        for key in (0, 191, 70, 1, 180, 90):
            model[key] = LARGEST[:32000 - key]
            check(c, b"+OK", "SET", key, model[key])
        for key in range(192):
            want = b"$" + model[key] if key in model else None
            check(c, want, "GET", key)
        for key in model:
            check(c, b":1", "DEL", key)


def forced_compaction(port):
    # Growing 260 MB of lists allocates another 260 MB. The first batch stays
    # below the compaction threshold. The second runs out of the 388 MiB heap
    # before the event loop can finish its usual slices.
    keys = range(1000, 5000)
    expiring = (1000, 3720, 4998)

    def payload(i):
        return bytes([i % 251]) * 65000 + str(i).encode()

    with connect(port) as c:
        for i in keys:
            check(c, b":1", "RPUSH", i, payload(i))
        for i in expiring:
            check(c, b":1", "EXPIRE", i, 900)
        for group in (keys[:2000], keys[2000:]):
            batch = b"".join(frame("RPUSH", i, "x") for i in group)
            assert len(batch) < REQUEST
            c[0].sendall(batch)
            for i in group:
                assert receive(c[1]) == b":2", i
        check(c, b":%d" % len(keys), "DBSIZE")
        for i in keys:
            check(c, [b"$" + payload(i), b"$x"], "LRANGE", i, 0, -1)
        for i in expiring:
            assert 800 < int(request(c, "TTL", i)[1:]) <= 900
        # Header (8) + key (4) + two entries (32) + 65005 bytes, aligned to 8.
        assert int(report(c, "memory")["Memory"]["used_memory"]) == len(keys) * 65056
    print("forced compaction OK")


def churn(port):
    # Random operations against a model, on a fresh database that fills up.
    # Changing value sizes makes the server move and compact its records.
    rng, model, full = random.Random(7), {}, 0
    with connect(port) as c:
        def pipeline(requests, expected):
            # Send and receive at once, or large pipelines block both sides.
            data = b"".join(frame(*r) for r in requests)
            sender = threading.Thread(target=c[0].sendall, args=(data,), daemon=True)
            sender.start()
            for r, want in zip(requests, expected):
                got = receive(c[1])
                assert got == want or want == b"-" and got.startswith(b"-"), (r[:2], want and want[:40], got and got[:40])
            sender.join()

        # Leave room for 1,024 more keys.
        filler = [b"f%d" % i for i in range(LIMIT - 1024)]
        pipeline([("SET", k, k) for k in filler], [b"+OK"] * len(filler))
        for _ in range(60):
            requests, expected = [], []
            for _ in range(400):
                key = b"k%d" % rng.randrange(1300)
                op = rng.choices(("SET", "GET", "DEL", "INCR", "EXPIRE", "TTL", "MSET",
                                  "GETDEL", "EXISTS"), (50, 20, 6, 15, 2, 7, 12, 3, 3))[0]
                room = key in model or len(model) < 1024
                args, want = [op, key], b"-"
                if op == "SET":
                    args.append(rng.choice((b"%d" % rng.randrange(99), rng.randbytes(
                        rng.choice((0, 7, 40, 700, 4096, 65536))))))
                    if room:
                        model[key], want = args[2], b"+OK"
                elif op == "MSET":
                    # All or nothing, and often with a repeated key.
                    pool = [key] + [b"k%d" % rng.randrange(1300) for _ in range(5)]
                    pairs = [(rng.choice(pool), rng.randbytes(rng.choice((0, 9, 50, 800, 9000))))
                             for _ in range(rng.randint(1, 7))]
                    args[1:] = [x for pair in pairs for x in pair]
                    room = len(model.keys() | dict(pairs).keys()) <= 1024
                    if room:
                        model.update(pairs)
                        want = b"+OK"
                elif op == "GETDEL":
                    want = b"$" + model.pop(key) if key in model else None
                elif op == "EXISTS":
                    args += [b"k%d" % rng.randrange(1300), key]
                    want = b":%d" % sum(k in model for k in args[1:])
                elif op == "GET":
                    want = b"$" + model[key] if key in model else None
                elif op == "DEL":
                    args += [b"k%d" % rng.randrange(1300), key]
                    want = b":%d" % sum(model.pop(k, None) is not None for k in args[1:])
                elif op == "INCR":
                    old = model.get(key, b"0")
                    if room and old.isdigit():
                        model[key] = b"%d" % (int(old) + 1)
                        want = b":" + model[key]
                elif op == "EXPIRE":
                    args.append(-1)
                    want = b":%d" % (model.pop(key, None) is not None)
                else:
                    want = b":-1" if key in model else b":-2"
                full += not room and op in ("SET", "INCR", "MSET")
                requests.append(args)
                expected.append(want)
            pipeline(requests, expected)
        assert full > 100, "the model never filled the table"
        check(c, b":%d" % (len(filler) + len(model)), "DBSIZE")
        keys = [b"k%d" % i for i in range(1300)]
        pipeline([("GET", k) for k in keys],
                 [b"$" + model[k] if k in model else None for k in keys])
        pipeline([("DEL", k) for k in keys], [b":%d" % (k in model) for k in keys])
        pipeline([("GET", k) for k in filler], [b"$" + k for k in filler])
        pipeline([("DEL", k) for k in filler], [b":1"] * len(filler))

        # A full table of expired keys makes room for as many new ones.
        for name in ("old%d", "new%d"):
            pipeline([("SET", name % i, i, "PX", 300) for i in range(LIMIT)], [b"+OK"] * LIMIT)
            time.sleep(0.4)
        check(c, None, "GET", "new7")


def capacity(port):
    # This test uses a fresh database.
    with connect(port) as c:
        for start in range(0, LIMIT, 1024):
            batch = range(start, start + 1024)
            c[0].sendall(b"".join(frame("SET", i, i) for i in batch))
            for _ in batch:
                assert receive(c[1]) == b"+OK"
        assert sorted(map(int, scan(c, "COUNT", 5000))) == list(range(LIMIT))
        assert request(c, "SET", "extra", "x").startswith(b"-OOM")
        assert request(c, "INCR", "extra").startswith(b"-OOM")
        check(c, b":%d" % LIMIT, "DBSIZE")
        check(c, b"-OOM store is full", "SET", "extra", "x", "NX")
        check(c, b"-OOM store is full", "DECRBY", "extra", 5)
        # MSET counts new keys against the free slots, and never stores a part.
        check(c, b"+OK", "MSET", 510, "a", 511, "b", 510, "c")
        check(c, [b"$c", b"$b"], "MGET", 510, 511)
        check(c, b"-OOM store is full", "MSET", 510, "lost", "extra", "x")
        check(c, b":2", "DEL", 510, 511)
        check(c, b"-OOM store is full", "MSET", 9, "lost", "e1", 1, "e2", 2, "e3", 3)
        check(c, [b"$9", None, None, None], "MGET", 9, "e1", "e2", "e3")
        check(c, b"+OK", "MSET", "e1", 1, "e2", 2, "e1", 3)
        check(c, b":%d" % LIMIT, "DBSIZE")
        check(c, b":2", "DEL", "e1", "e2")
        check(c, b"+OK", "MSET", 510, 510, 511, 511)
        # Expired keys make room for some of the pairs, which is not enough.
        check(c, b"+OK", "MSET", 8, 8, 9, 9)
        check(c, b":1", "PEXPIRE", 8, 50)
        check(c, b":1", "PEXPIRE", 9, 50)
        time.sleep(0.1)
        check(c, b"-OOM store is full", "MSET", "e1", 1, "e2", 2, "e3", 3)
        check(c, b":%d" % (LIMIT - 2), "DBSIZE")
        check(c, b"+OK", "MSET", 8, 8, 9, 9)
        check(c, b":1", "PEXPIRE", 8, 50)
        time.sleep(0.1)
        check(c, b"+OK", "MSET", 510, 510, "e1", 1)
        check(c, b":1", "DEL", "e1")
        check(c, b"+OK", "SET", 8, 8)
        check(c, b"+OK", "SET", 512, "updated")
        check(c, b"$updated", "GET", 512)
        check(c, b":1", "DEL", 512)
        check(c, b":1", "INCR", "extra")
        check(c, b"+OK", "SET", 0, 0, "PX", 40)
        time.sleep(0.1)
        check(c, b"+OK", "SET", "another", 2)
        check(c, None, "GET", 0)
        check(c, b"$%d" % (LIMIT - 1), "GET", LIMIT - 1)

        # A stale minimum after PERSIST requires a sweep. A later expiration
        # must still make room, even without looking up that key first.
        check(c, b"+OK", "SET", 1, "x", "PX", 50)
        check(c, b":1", "PERSIST", 1)
        check(c, b"+OK", "SET", 2, "x", "PX", 400)
        time.sleep(0.1)
        check(c, b"-OOM store is full", "SET", "pending", "x")
        time.sleep(0.4)
        check(c, b"+OK", "SET", "pending", "x")
        check(c, b"$x", "GET", 1)
        check(c, None, "GET", 2)
        check(c, b":1", "EXPIRE", 3, 1)
        check(c, b"-OOM store is full", "INCR", "future")
        time.sleep(1.1)
        check(c, b":1", "INCR", "future")
        check(c, None, "GET", 3)


def memory_limit(port):
    # Each numeric key costs 16 bytes including the header and alignment.
    # The 4,095 longest values leave exactly 16 bytes for "small".
    count = MEMORY_MAX // (len(LARGEST) + 16)
    with connect(port) as c:
        for i in range(count):
            check(c, b"+OK", "SET", i, LARGEST)
        check(c, b"+OK", "SET", "small", "old")
        assert int(report(c, "memory")["Memory"]["used_memory"]) == MEMORY_MAX
        for args in (("SET", "more", ""), ("SET", "small", LARGEST)):
            assert request(c, *args) == b"-OOM store is full"
        check(c, None, "GET", "more")
        check(c, b"$old", "GET", "small")
        check(c, b"+OK", "SET", 5, LARGEST[::-1])
        check(c, b"$" + LARGEST[::-1], "GET", 5)
        # Make room for the sorted set but not both 30,000-byte values.
        check(c, b"+OK", "SET", 0, LARGEST[:32768])
        check(c, b":3", "ZADD", "queue", 1, "a", 2, "b", 3, "c")
        # MSET needs room for its final state only, whatever the order of its pairs.
        check(c, b"-OOM store is full", "MSET", "small", "lost", "a", b"a" * 30000, "b", b"b" * 30000)
        check(c, [b"$old", None, None], "MGET", "small", "a", "b")
        check(c, b"+OK", "MSET", "a", b"a" * 60000, 5, "short")
        check(c, [b"$" + b"a" * 60000, b"$short"], "MGET", "a", 5)
        check(c, b"-OOM store is full", "MSET", "small", "lost", 5, LARGEST)
        check(c, b"+OK", "MSET", 5, LARGEST, "a", "")
        check(c, b"+OK", "MSET", "a", b"a" * 60000, "a", "last")
        check(c, [b"$last", b"$" + LARGEST, b"$old"], "MGET", "a", 5, "small")
        check(c, b":1", "DEL", "a")
        # Deleted, shrunk and expired values make room again.
        check(c, b":1", "DEL", 6)
        check(c, b"+OK", "SET", "small", LARGEST)
        check(c, b"+OK", "SET", 7, "short")
        check(c, b"+OK", "SET", "soon", LARGEST, "PX", 200)
        assert request(c, "SET", "more", LARGEST).startswith(b"-OOM")
        time.sleep(0.3)
        check(c, b"+OK", "SET", "more", LARGEST)
        check(c, None, "GET", "soon")
        # Fill the rest with small keys, then a counter must be refused too.
        i = 0
        while request(c, "SET", "f%d" % i, b"x" * 1000) == b"+OK":
            i += 1
        while request(c, "SET", "g%d" % i, "") == b"+OK":
            i += 1
        assert request(c, "INCR", "counter").startswith(b"-OOM")
        check(c, [b"$a", b"$1"], "ZPOPMIN", "queue")  # removing works in a full store
        check(c, b":1", "ZREMRANGEBYRANK", "queue", 0, 0)
        check(c, [b"$c", b"$3"], "ZRANGE", "queue", 0, -1, "WITHSCORES")
        while request(c, "SET", "h%d" % i, "") == b"+OK":
            i += 1
        assert request(c, "HSET", "hash", "a", "v").startswith(b"-OOM")
        assert request(c, "HSETNX", "hash", "a", "v").startswith(b"-OOM")
        assert request(c, "HINCRBY", "hash", "a", 1).startswith(b"-OOM")
        assert request(c, "ZADD", "scores", 1, "m").startswith(b"-OOM")
        assert request(c, "SADD", "set", "m").startswith(b"-OOM")
        assert request(c, "RPUSH", "list", "m").startswith(b"-OOM")
        check(c, [], "HKEYS", "hash")
        check(c, [], "ZRANGE", "scores", 0, -1)
        check(c, None, "GET", "counter")
        check(c, b"$" + LARGEST, "GET", count - 1)
