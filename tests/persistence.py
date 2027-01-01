"""Snapshots, failed saves, recovery and restart consistency."""
import contextlib
import errno
import io
import random
import subprocess
import tarfile
import time

from common import (LARGEST, LIMIT, LOCKED, check, connect, container_id, container_log, docker,
                    fail_syscall, frame, receive, report, request, scan, server,
                    test_volume, wait_for)

FAST_SAVE = ("MOVKV_SAVE_INTERVAL=1",)


def saved(s):
    return s["rdb_changes_since_last_save"] == s["rdb_bgsave_in_progress"] == "0"


def wait_saved(c):
    status = wait_for(lambda: report(c, "persistence")["Persistence"], saved)
    assert status["rdb_last_bgsave_status"] == "ok", status


def save_interval(arch):
    # A misspelled name leaves the default intact. Both settings work together.
    for seconds, setting in ((5, "MOVKV_SAVE_INTERVALS=1"), (2, "MOVKV_SAVE_INTERVAL=2")):
        env = [setting, "MOVKV_PASSWORD=s"]
        with test_volume() as volume, server(arch, volume, env=env) as port, connect(port) as c:
            check(c, LOCKED, "PING")
            check(c, b"+OK", "AUTH", "s")
            start = time.monotonic()
            check(c, b"+OK", "SET", "k", "v")
            wait_saved(c)
            elapsed = time.monotonic() - start
            assert seconds - 0.1 <= elapsed < seconds + 2, (seconds, elapsed)

    for value in ("", "0", "-1", "1s", "01", "2147483648", "9223372036854775808"):
        result = subprocess.run(["docker", "run", "--rm", "--platform", "linux/" + arch,
                                 "-e", "MOVKV_SAVE_INTERVAL=" + value, "movkv:" + arch],
                                timeout=20, capture_output=True)
        assert result.returncode == 1 and b"MOVKV_SAVE_INTERVAL" in result.stderr, result
    print("save interval OK")


def save_status(arch):
    # A file system too small for the longest value makes a save fail for real.
    options = ["--tmpfs", "/data:size=64k,mode=1777"]
    with server(arch, env=FAST_SAVE, options=options) as port, connect(port) as c:
        def status():
            return report(c, "persistence")["Persistence"]

        assert status() == {"loading": "0", "persistence_enabled": "1", "rdb_changes_since_last_save": "0",
                            "rdb_bgsave_in_progress": "0", "rdb_last_save_time": "0",
                            "rdb_last_bgsave_status": "ok"}
        start = int(time.time())
        check(c, b"+OK", "SET", "k", "v")
        assert status()["rdb_changes_since_last_save"] == "1" and status()["rdb_last_save_time"] == "0"
        good = wait_for(status, saved)
        assert good["rdb_last_bgsave_status"] == "ok"
        assert start <= int(good["rdb_last_save_time"]) <= time.time()
        check(c, b"+OK", "SET", "big", LARGEST)
        failed = wait_for(status, lambda s: s["rdb_last_bgsave_status"] == "err")
        assert not saved(failed) and failed["rdb_last_save_time"] == good["rdb_last_save_time"]
        check(c, b":1", "DEL", "big")
        again = wait_for(status, lambda s: s["rdb_last_bgsave_status"] == "ok")
        assert saved(again) and int(again["rdb_last_save_time"]) > int(good["rdb_last_save_time"])
        assert b"background save failed" in container_log(port)
    # The disk can also fill up between the last record and the checksum. The header, the
    # record of a one-byte key and the end marker take 41 bytes.
    with server(arch, env=FAST_SAVE, options=options) as port, connect(port) as c:
        check(c, b"+OK", "SET", "k", LARGEST[:-41])
        wait_for(status, lambda s: s["rdb_last_bgsave_status"] == "err")
        check(c, b"+OK", "SET", "k", LARGEST[:-49])
        assert saved(wait_for(status, lambda s: s["rdb_last_bgsave_status"] == "ok"))
    print("save status OK")


def disconnect_during_save(arch):
    # The process that saves a snapshot has copies of the sockets. They must not
    # keep a closed connection open or its events coming.
    with test_volume() as volume, server(arch, volume, env=FAST_SAVE) as port, connect(port) as c:
        def connected():
            return int(report(c, "clients")["Clients"]["connected_clients"])

        def saving():
            return report(c, "persistence")["Persistence"]["rdb_bgsave_in_progress"] == "1"

        def wait_until_saving(expected):
            # Without pauses, because a save can be over in a few milliseconds.
            deadline = time.monotonic() + 10
            while saving() != expected:
                assert time.monotonic() < deadline, expected

        for i in range(900):  # a large store takes longer to save
            check(c, b"+OK", "SET", i, LARGEST)
        closed_in_time = 0
        for attempt in range(10):
            wait_until_saving(False)
            with connect(port) as last:
                with contextlib.ExitStack() as stack:
                    for _ in range(20):
                        check(stack.enter_context(connect(port)), b"+PONG", "PING")
                    check(last, b"+PONG", "PING")
                    check(c, b"+OK", "SET", 0, LARGEST)
                    wait_until_saving(True)
                check(last, b"+OK", "QUIT")
                assert last[1].read() == b""
                closed_in_time += saving()
            # The old clients leave no trace, and new ones can use their slots.
            wait_until_saving(False)
            wait_for(connected, lambda count: count <= 1)
            assert connected() == 1, connected()
            with connect(port) as first, connect(port) as second:
                for _ in range(20):
                    check(first, b"$first", "PING", "first")
                    check(second, b"$second", "PING", "second")
                assert connected() == 3, connected()
            if closed_in_time and attempt >= 2:
                break
        assert closed_in_time, "QUIT closes the connection only after the save"
    print("disconnects during a save OK")


def failed_commits(arch):
    with test_volume() as volume:
        with server(arch, volume, stop=True) as port, connect(port) as c:
            check(c, b"+OK", "SET", "version", "saved")
            check(c, b":3", "RPUSH", "jobs", "one", "two", "one")

        for name in ("fsync", "renameat"):
            with fail_syscall(name, errno.EIO) as options, \
                    server(arch, volume, env=FAST_SAVE, options=options) as port:
                ident = container_id(port)
                before = snapshot_bytes(ident)
                with connect(port) as c:
                    def status():
                        return report(c, "persistence")["Persistence"]

                    last = status()["rdb_last_save_time"]
                    check(c, b"+OK", "SET", "version", "new")
                    check(c, b"$one", "LPOP", "jobs")
                    failed = wait_for(status, lambda s: s["rdb_last_bgsave_status"] == "err")
                    assert failed["rdb_changes_since_last_save"] == "1", (name, failed)
                    assert failed["rdb_last_save_time"] == last, (name, failed)
                    check(c, b"$new", "GET", "version")
                    check(c, b":2", "LLEN", "jobs")
                    assert snapshot_bytes(ident) == before, name
            # Kill without a final save. The incomplete .tmp must be ignored.
            with server(arch, volume) as port, connect(port) as c:
                check(c, b"$saved", "GET", "version")
                check(c, [b"$one", b"$two", b"$one"], "LRANGE", "jobs", 0, -1)

        with server(arch, volume, stop=True) as port, connect(port) as c:
            check(c, b"+OK", "SET", "version", "recovered")
        with server(arch, volume) as port, connect(port) as c:
            check(c, b"$recovered", "GET", "version")
    print("failed commits OK")


def random_leagues(c, rng):
    # Sorted sets with every kind of score, built by inserting, moving and adding.
    def score():
        return rng.choice((
            lambda: rng.randrange(-20, 20), lambda: rng.randrange(-10**15, 10**15),
            lambda: "%.3f" % rng.uniform(-2, 2), lambda: "%.9f" % rng.uniform(-0.001, 0.001),
            lambda: "%de%d" % (rng.randrange(-99, 99), rng.randrange(-300, 300)),
            lambda: rng.choice(("-inf", "inf", "0", "-0.0", "1e308", "-4.9e-324"))))()

    requests = []
    for key in range(30):
        members = [b"", b"\0", b"\xff"] + [rng.randbytes(rng.randrange(1, 9)) for _ in range(40)]
        for _ in range(60):
            requests.append(("ZADD", "league%d" % key, *(x for _ in range(5) for x in (
                score(), rng.choice(members)))))
            requests.append(("ZINCRBY", "league%d" % key, rng.randrange(-5, 5), rng.choice(members)))
    c[0].sendall(b"".join(frame(*r) for r in requests))
    for r in requests:
        reply = receive(c[1])
        assert reply and not reply.startswith(b"-"), (r, reply)
    return leagues(c)


def leagues(c):
    return [request(c, "ZRANGE", "league%d" % key, 0, -1, "WITHSCORES") for key in range(30)]


def random_restarts(arch):
    # Keep a model outside the server. Reuse the same key names across databases
    # and leave some entries untouched so they survive several generations.
    rng = random.Random(41)
    keys = [b"k\0%d" % i for i in range(16)]
    state = {db: {} for db in (0, 7, 15)}

    def replace(c, key, kind):
        v = rng.randbytes(rng.choice((0, 1, 257, 1024, 8000)))
        blob = b"$" + v
        if kind == "SET":
            check(c, b"+OK", "SET", key, v)
            return ("GET", key), blob
        if kind == "HSET":
            check(c, b":1", "HSET", key, "f", v)
            return ("HGETALL", key), [b"$f", blob]
        if kind == "RPUSH":
            check(c, b":3", "RPUSH", key, v, "middle", v)
            return ("LRANGE", key, 0, -1), [blob, b"$middle", blob]
        if kind == "SADD":
            check(c, b":2", "SADD", key, v, v + b"!")
            return ("SMEMBERS", key), [blob, blob + b"!"]
        assert kind == "ZADD"
        check(c, b":2", "ZADD", key, 2, v, -1, v + b"!")
        return ("ZRANGE", key, 0, -1, "WITHSCORES"), [blob + b"!", b"$-1", blob, b"$2"]

    def change(c, model):
        # Write one expiring and one persistent key of each type, delete two.
        commands = ("SET", "HSET", "RPUSH", "SADD", "ZADD")
        selected = iter(rng.sample(keys, 2 * len(commands) + 2))
        for expires in (True, False):
            for command in commands:
                key = next(selected)
                check(c, b":%d" % (key in model), "DEL", key)
                args, want = replace(c, key, command)
                if expires:
                    check(c, b":1", "EXPIRE", key, 900)
                model[key] = args, want, expires
        for key in selected:
            check(c, b":%d" % (key in model), "DEL", key)
            model.pop(key, None)

    def verify(c):
        for db, model in state.items():
            check(c, b"+OK", "SELECT", db)
            assert sorted(scan(c, "COUNT", 1000)) == sorted(model), db
            check(c, b":%d" % len(model), "DBSIZE")
            for key, (args, expected, expires) in model.items():
                actual = request(c, *args)
                if args[0] == "SMEMBERS":
                    actual = sorted(actual)
                assert actual == expected, (db, key, args)
                ttl = int(request(c, "TTL", key)[1:])
                assert (0 < ttl <= 900 if expires else ttl == -1), (db, key, ttl)

    with test_volume() as volume:
        for generation in range(4):
            # Alternate a normal stop with a kill after a confirmed timer save.
            stop = generation % 2 == 0
            with server(arch, volume, stop=stop, env=FAST_SAVE) as port, connect(port) as c:
                verify(c)
                for db, model in state.items():
                    check(c, b"+OK", "SELECT", db)
                    change(c, model)
                if not stop:
                    wait_saved(c)
        with server(arch, volume) as port, connect(port) as c:
            verify(c)
    print("random restarts OK")


def persistence(arch):
    value = LARGEST
    # Mix records on both sides of the buffer/iovec cutoff. A batch can
    # exhaust either header space or vectors before reaching the trailer.
    sizes = (0, 1019, 1020, 1021, 4097, 37)
    mixed = [(b"M%03d" % i, value[:sizes[i % len(sizes)]]) for i in range(384)]
    with test_volume() as volume:
        # A normal stop saves changes that the timer has not reached yet.
        with server(arch, volume, stop=True, env=["MOVKV_SAVE_INTERVAL=10"]) as port, connect(port) as c:
            check(c, b"+OK", "SET", b"", b"")
            check(c, b":3", "HSET", "hash", "x", "1", "y", "2", b"", b"\0")
            check(c, b":-4", "HINCRBY", "hash", "x", -5)
            check(c, b":1", "HDEL", "hash", "y")
            check(c, b":5", "ZADD", "scores", "1.5", "x", "-2", "y", -9, "low", 7, "p", 8, "q")
            check(c, [b"$low", b"$-9"], "ZPOPMIN", "scores")
            check(c, b":2", "ZREMRANGEBYSCORE", "scores", 7, 8)
            check(c, b":4", "RPUSH", "jobs", "b", "a", "", "b")
            check(c, b":5", "LPUSH", "jobs", b"\0")
            check(c, b"+OK", "LTRIM", "jobs", 0, 3)
            check(c, b":1", "EXPIRE", "jobs", 100)
            check(c, b":4", "SADD", "online", "a", "b", "", b"\0")
            check(c, b":1", "SREM", "online", "a")
            check(c, b":1", "EXPIRE", "online", 100)
            ranked = random_leagues(c, random.Random(19))
            assert min(map(len, ranked)) > 50
            check(c, b":1", "EXPIRE", "scores", 100)
            check(c, b"+OK", "SET", bytes(range(256)), value)
            c[0].sendall(b"".join(frame("SET", k, v) for k, v in mixed))
            for _ in mixed:
                assert receive(c[1]) == b"+OK"
            check(c, b"+OK", "MSET", "stay", "x", "taken", "x")
            check(c, b"$x", "GETEX", "stay", "EX", 100)
            check(c, b"+OK", "SET", "stay", "x", "XX", "KEEPTTL")
            check(c, b"+OK", "SET", "gone", "x", "PX", 900)
            check(c, b"+OK", "SET", "deleted", "x")
            check(c, b":1", "DEL", "deleted")
            check(c, b":1", "INCR", "n")
            check(c, b"+OK", "SELECT", 15)
            check(c, b"+OK", "SET", "n", "fifteen", "EX", 100)
            check(c, b"+OK", "SET", b"k" * 256, value)
            check(c, b":1", "HSET", "stay", "x", "1")
        time.sleep(0.9)
        with server(arch, volume, env=FAST_SAVE) as port, connect(port) as c:
            loaded = report(c)["Persistence"]  # the time comes from the file
            assert 0 <= time.time() - int(loaded["rdb_last_save_time"]) < 60, loaded
            assert loaded["rdb_changes_since_last_save"] == "0", loaded
            check(c, b"$", "GET", b"")
            check(c, b"$\0", "HGET", "hash", "")
            check(c, [b"$x", b"$-4", b"$", b"$\0"], "HGETALL", "hash")
            check(c, [b"$y", b"$-2", b"$x", b"$1.5"], "ZRANGE", "scores", 0, -1, "WITHSCORES")
            assert 0 < int(request(c, "TTL", "scores")[1:]) < 100
            check(c, b":2", "DEL", "hash", "scores")
            check(c, [b"$\0", b"$b", b"$a", b"$"], "LRANGE", "jobs", 0, -1)
            assert 0 < int(request(c, "TTL", "jobs")[1:]) < 100
            check(c, b":1", "DEL", "jobs")
            check(c, [b"$b", b"$", b"$\0"], "SMEMBERS", "online")
            assert 0 < int(request(c, "TTL", "online")[1:]) < 100
            assert len(request(c, "SPOP", "online", 9)) == 3
            assert leagues(c) == ranked
            for key in range(30):
                check(c, b":1", "DEL", "league%d" % key)
            check(c, b"$" + value, "GET", bytes(range(256)))
            c[0].sendall(b"".join(frame("GET", k) for k, _ in mixed))
            for _, v in mixed:
                assert receive(c[1]) == b"$" + v
            c[0].sendall(b"".join(frame("DEL", k) for k, _ in mixed))
            for _ in mixed:
                assert receive(c[1]) == b":1"
            assert 80 < int(request(c, "TTL", "stay")[1:]) < 100
            for key in ("gone", "deleted"):
                check(c, None, "GET", key)
            check(c, b":2", "INCR", "n")
            check(c, b":1", "PERSIST", "stay")
            check(c, None, "GET", b"k" * 256)
            check(c, b"+OK", "SELECT", 15)
            assert sorted(scan(c)) == [b"k" * 256, b"n", b"stay"]
            check(c, b"$fifteen", "GET", "n")
            assert 80 < int(request(c, "TTL", "n")[1:]) < 100
            check(c, b"$" + value, "GET", b"k" * 256)
            check(c, b"$1", "HGET", "stay", "x")
            check(c, b":3", "DEL", "n", b"k" * 256, "stay")
            check(c, b"+OK", "SELECT", 0)
            wait_saved(c)
            check(c, b"$x", "GETDEL", "taken")  # the only change for the next save
            wait_saved(c)
        # The timer saved those changes before the kill. Now crash under load.
        with server(arch, volume, env=FAST_SAVE) as port, connect(port) as c:
            check(c, b"$2", "GET", "n")
            check(c, b":-1", "TTL", "stay")
            check(c, None, "GET", "taken")
            start, early, last = time.monotonic(), 0, 0
            while time.monotonic() - start < 3:
                c[0].sendall(frame("INCR", "busy") * 200)
                last = [int(receive(c[1])[1:]) for _ in range(200)][-1]
                if time.monotonic() - start < 0.5:
                    early = last
        with server(arch, volume, stop=True) as port, connect(port) as c:
            assert early < int(request(c, "GET", "busy")[1:]) <= last
            check(c, b"$" + value, "GET", bytes(range(256)))
            check(c, b":5", "DEL", b"", bytes(range(256)), "stay", "n", "busy")
            # Fill the store with as many keys and nearly as much data as it holds.
            chunks = [range(i, i + 64) for i in range(0, LIMIT, 64)]
            for chunk in chunks:
                c[0].sendall(b"".join(frame("SET", i, b"%05d" % i + value[5:4000]) for i in chunk))
                assert [receive(c[1]) for _ in chunk] == [b"+OK"] * 64
        with server(arch, volume, stop=True) as port, connect(port) as c:
            for chunk in chunks:
                c[0].sendall(b"".join(frame("GET", i) for i in chunk))
                assert [receive(c[1]) for _ in chunk] == [b"$%05d" % i + value[5:4000] for i in chunk]
            assert request(c, "SET", "extra", "x").startswith(b"-OOM")
            for chunk in chunks:
                c[0].sendall(b"".join(frame("SET", i, "small") for i in chunk))
                assert [receive(c[1]) for _ in chunk] == [b"+OK"] * 64
        damaged_files(arch, volume)
    print("snapshots OK")


def seal(data):
    # Add the checksum of a snapshot, which hashes words of 8 bytes. The last one may overlap.
    total = 0
    for i in [*range(0, len(data) - 8, 8), len(data) - 8]:
        total = (total ^ int.from_bytes(data[i:i + 8], "little")) * 0x2545f4914f6cdd1d % 2**64
        total ^= total >> 32
    return data + total.to_bytes(8, "little")


def snapshot_bytes(ident):
    out = subprocess.check_output(["docker", "cp", ident + ":/data/movkv.db", "-"])
    with tarfile.open(fileobj=io.BytesIO(out)) as archive:
        return archive.extractfile("movkv.db").read()


def damaged_files(arch, volume):
    # A damaged snapshot must stop the server and stay on disk for recovery.
    ident = docker("create", "--read-only", "--platform", "linux/" + arch,
                   "-v", volume + ":/data", "movkv:" + arch)

    def write(data):
        out = io.BytesIO()
        with tarfile.open(fileobj=out, mode="w") as archive:
            info = tarfile.TarInfo("movkv.db")
            info.size, info.mode = len(data), 0o644
            archive.addfile(info, io.BytesIO(data))
        subprocess.run(["docker", "cp", "-", ident + ":/data"], input=out.getvalue(),
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    try:
        whole = snapshot_bytes(ident)
        good = whole[:-8]
        assert good[:8] == b"MOVKV_02" and len(good) > LIMIT * 16 and whole == seal(good)
        extra = (1 << 16 | 6).to_bytes(8, "little") + bytes(8) + b"extra" + b"x"

        def malformed(kind, payload):
            tag = (kind << 40 | len(payload) << 16 | 1).to_bytes(8, "little")
            return good[:16] + tag + bytes(8) + payload + bytes(8)

        def league(*members):
            # One byte for the score, so the rank is 1, or -1 if it is negative.
            return malformed(2, b"".join(
                len(name).to_bytes(4, "little") + len(score).to_bytes(4, "little")
                + (-1 if score[:1] == b"-" else 1).to_bytes(8, "little", signed=True) + name + score
                for name, score in members))

        # The builders are right: a set, a list and a sorted set that load. Each of those
        # below breaks the order.
        ordered = league((b"b", b"-2"), (b"a", b"-1"), (b"", b"1"), (b"a", b"1"), (b"ab", b"1"),
                         (b"a2", b"9"))
        names = b"\1" + bytes(15) + b"m" + bytes(16)
        loads = seal(malformed(3, names)[:-8] + malformed(4, names + names)[16:-8] + ordered[16:])
        write(loads)
        docker("start", ident)
        wait_for(lambda: docker("inspect", "-f", "{{.State.Running}}", ident) + subprocess.run(
            ["docker", "logs", ident], capture_output=True, text=True).stderr,
            lambda out: out.startswith("true") and "ready" in out)
        docker("kill", ident)
        unordered = [league(*members) for members in (
            [(b"alice", b"1"), (b"bob", b"9"), (b"carl", b"3")],  # one damaged byte
            [(b"a", b"1"), (b"b", b"2"), (b"c", b"0")], [(b"a", b"1"), (b"b", b"-1")],
            [(b"a", b"-1"), (b"b", b"-2")], [(b"b", b"1"), (b"a", b"1")],
            [(b"ab", b"1"), (b"a", b"1")], [(b"a", b"1"), (b"a", b"1")])]

        # One changed byte anywhere: in the clock, in every part of a small file, in a large
        # one and in the checksum. A set must not load with the same member twice.
        def changed(data, at, new=None):
            return data[:at] + bytes([data[at] ^ 1 if new is None else new]) + data[at + 1:]

        users = seal(malformed(3, b"".join(b"\3" + bytes(15) + b"u:%d" % i for i in (1, 2, 3))))
        twice = changed(users, users.index(b"u:3") + 2, ord("1"))
        assert twice.count(b"u:1") == 2
        rng = random.Random(37)
        unsealed = [b"", whole[:7], good, whole[:-1], whole + b"\0", twice, changed(loads, 8),
                    changed(loads, len(loads) - 1), *(changed(loads, i) for i in range(16, len(loads), 23)),
                    *(changed(whole, rng.randrange(len(whole))) for _ in range(5)),
                    whole[:4096] + whole[4104:4112] + whole[4096:4104] + whole[4112:]]  # swapped words

        # With a valid checksum the contents still have to make sense.
        sealed = (*unordered, b"MOVKV_01" + good[8:], good[:20], good[:-8], good[:-5000], good + b"\0" * 8,
                    b"X" + good[1:], good[:16] + b"\xff" * 8 + good[24:],
                    malformed(3, b""), malformed(1, bytes(15)),
                    # an unknown type, and sets and lists that are empty or have a rank or a value
                    malformed(5, bytes(16)), malformed(4, b""),
                    *(malformed(kind, entry) for kind in (3, 4) for entry in (
                        bytes(8) + b"\1" + bytes(7), b"\1" + bytes(3) + b"\1" + bytes(11) + b"mv")),
                    # database 16, and a key of 257 bytes in database 1
                    good[:16] + (16 << 9 | 1).to_bytes(8, "little") + bytes(16),
                    good[:16] + (1 << 9 | 258).to_bytes(8, "little") + bytes(8 + 257 + 8),
                    malformed(1, b"\xff" * 8 + bytes(8)), malformed(2, bytes(16)),
                    malformed(2, bytes(4) + (1).to_bytes(4, "little") + bytes(8) + b"5"),
                    good[:16] + bytes(len(good) - 16), good[:-8] + extra + bytes(8))
        for bad in (*unsealed, *map(seal, sealed)):
            write(bad)
            result = subprocess.run(["docker", "start", "-a", ident], timeout=10,
                                    capture_output=True)
            assert result.returncode == 1, (result, bad[:32], len(bad))
            assert b"refusing to start" in result.stderr, result
            assert snapshot_bytes(ident) == bad
    finally:
        docker("rm", "-f", ident)
