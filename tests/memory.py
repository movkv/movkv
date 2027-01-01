"""Measure the same MovKV process through repeated updates and temporary peaks."""
import contextlib
import sys

from common import (TEST_IMAGE, LARGEST, check, connect, container_id, docker, frame,
                    receive, report, request, server, wait_for)


@contextlib.contextmanager
def memory_probe(port):
    # The server is PID 1 in its own namespace. Read its page counts from a
    # separate container with the same uid and gid. MovKV itself has no shell.
    observer = docker("run", "-d", "--pull=never", "--pid=container:" + container_id(port),
                      "--network=none", "--read-only", "--cap-drop=ALL", "--user=65534:0",
                      TEST_IMAGE, "tail", "-f", "/dev/null")

    def kib():
        # Include swapped-out pages so swapping cannot look like reclamation.
        lines = docker("exec", observer, "cat", "/proc/1/smaps_rollup").splitlines()
        sizes = {name: int(size) for name, size, _ in map(str.split, lines[1:])}
        return sizes["Anonymous:"] + sizes["Swap:"]

    try:
        yield kib
    finally:
        docker("rm", "-f", observer)


def updates(c):
    # Each new entry is larger than the previous one, forcing the four
    # 16 KiB collections to move even when the last removal left spare room.
    commands = []
    for size in range(8, 257, 8):
        item = LARGEST[:size]
        commands.extend([
            (("SET", "tmp", item), b"+OK"), (("SET", "tmp", item[::-1]), b"+OK"),
            (("GET", "tmp"), b"$" + item[::-1]), (("DEL", "tmp"), b":1"),
            (("HSET", "hash", "tmp", item), b":1"), (("HDEL", "hash", "tmp"), b":1"),
            (("RPUSH", "list", item), b":2"), (("RPOP", "list"), b"$" + item),
            (("SADD", "set", item), b":1"), (("SREM", "set", item), b":1"),
            (("ZADD", "zset", 2, item), b":1"), (("ZREM", "zset", item), b":1"),
        ])
    batch = b"".join(frame(*args) for args, _ in commands)
    for _ in range(8):
        c[0].sendall(batch)
        for args, expected in commands:
            actual = receive(c[1])
            assert actual == expected, (args, expected, actual)


def client_buffers(port, kib):
    # Touch the input and output buffers of eight different client slots.
    # MGET buffers the entire array even when a single GET can borrow bytes.
    before = kib()
    with contextlib.ExitStack() as stack:
        readers = [stack.enter_context(connect(port)) for _ in range(8)]
        for reader in readers:
            check(reader, b"$" + LARGEST, "PING", LARGEST)
            check(reader, [b"$" + LARGEST] * 15, "MGET", *(["blob"] * 15))
        peak = kib()
        assert peak >= before + len(readers) * 960, (before, peak)
        # Releasing one slot must leave its neighbours usable.
        for reader in readers:
            check(reader, b"+OK", "QUIT")
            assert reader[1].read() == b""


def memory(arch, rounds):
    assert rounds > 0
    with server(arch, options=["--init=false"]) as port, connect(port) as c, memory_probe(port) as kib:
        value = LARGEST[:16384]
        check(c, b"+OK", "SET", "blob", LARGEST)
        check(c, b":1", "HSET", "hash", "f", value)
        check(c, b":1", "RPUSH", "list", value)
        check(c, b":1", "SADD", "set", value)
        check(c, b":1", "ZADD", "zset", 1, value)
        keys = ["blob", "hash", "list", "set", "zset"]
        live = sum(int(request(c, "MEMORY", "USAGE", k)[1:]) for k in keys)

        def accounting(count, size):
            check(c, b":%d" % count, "DBSIZE")
            actual = int(report(c, "memory")["Memory"]["used_memory"])
            assert actual == size, (actual, size)

        def check_store():
            accounting(len(keys), live)
            check(c, b"$" + LARGEST, "GET", "blob")
            check(c, b"$" + value, "HGET", "hash", "f")
            check(c, [b"$" + value], "LRANGE", "list", 0, -1)
            check(c, [b"$" + value], "SMEMBERS", "set")
            check(c, [b"$" + value], "ZRANGE", "zset", 0, -1)

        check_store()
        baseline = kib()
        # The allocator can keep a tail the size of the live records plus
        # 64 KiB. Allow for page rounding, index pages and shared scratch too.
        margin = 512
        high = last = baseline

        def settled(mode, i):
            nonlocal high, last
            # A reply can arrive before the last compaction slice finishes.
            try:
                last = wait_for(kib, lambda used: used <= baseline + margin)
            except AssertionError as error:
                raise AssertionError(f"{mode} round {i}: still using {error} KiB, "
                                     f"baseline {baseline} KiB + {margin} KiB allowed") from error
            high = max(high, last)

        for i in range(1, 3):
            client_buffers(port, kib)
            check_store()
            settled("disconnect", i)

        for i in range(1, rounds + 1):
            updates(c)
            check_store()
            settled("updates", i)

        # Grow by 8 MiB, then independently exercise three ways of giving
        # the pages back. A short numeric key and its header take 16 bytes.
        burst = range(128)
        added = len(burst) * len(LARGEST) // 1024
        for i in range(1, rounds + 1):
            for mode in ("delete", "shrink", "expire"):
                for k in burst:
                    check(c, b"+OK", "SET", k, LARGEST)
                accounting(len(keys) + len(burst), live + len(burst) * (16 + len(LARGEST)))
                peak = kib()
                assert abs(peak - baseline - added) <= margin, (mode, i, baseline, peak)
                if mode == "shrink":
                    for k in burst:
                        check(c, b"+OK", "SET", k, "")
                    accounting(len(keys) + len(burst), live + len(burst) * 16)
                    settled(mode, i)
                if mode == "expire":
                    for k in burst:
                        check(c, b":1", "PEXPIRE", k, 1)
                    # DBSIZE skips expired keys. Look them up to retire their records.
                    wait_for(lambda: request(c, "DBSIZE"), lambda n: n == b":%d" % len(keys))
                    for k in burst:
                        check(c, None, "GET", k)
                else:
                    for k in burst:
                        check(c, b":1", "DEL", k)
                check_store()
                settled(mode, i)
        print(f"linux/{arch}: {rounds} rounds, {live} live bytes, "
              f"anonymous memory (KiB) warm {baseline}, max after compaction {high}, final {last} OK")


if __name__ == "__main__":
    memory(sys.argv[1], int(sys.argv[2]))
