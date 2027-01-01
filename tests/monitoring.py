"""Server logs, INFO and memory accounting."""
import contextlib
import random
import time

from common import (LARGEST, MEMORY_MAX, check, connect, container_log, error, frame, hello_id,
                    receive, report, request, wait_for)


def info(port):
    every = ["Server", "Clients", "Memory", "Persistence", "Stats", "Keyspace"]
    server_only = (b"$# Server\r\nredis_version:6.2.0\r\nserver_name:movkv\r\n"
                   b"redis_mode:standalone\r\ntcp_port:6379\r\n")
    with connect(port) as c:
        for sections in [("server",), ("SERVER",), ("server", "x"), ("nosuch", "Server", "server")]:
            check(c, server_only, "INFO", *sections)
        for sections in [(), ("all",), ("default",), ("Everything",), ("stats", "ALL")]:
            assert list(report(c, *sections)) == every, sections
        for name in every:
            assert list(report(c, name)) == list(report(c, name.swapcase())) == [name]
        assert list(report(c, "keyspace", "memory", "server", "memory")) == ["Server", "Memory", "Keyspace"]
        for sections in [("commandstats",), ("replication", "cpu"), ("",), ("al",), ("alls",), ("serves",),
                         ("xerver",), ("server1",), ("persistenc",), ("persistencX",), (b"all\0",)]:
            check(c, b"$", "info", *sections)


def monitoring(port):
    # Needs a fresh server without a volume.
    with connect(port) as c:
        first = report(c)
        assert first["Clients"] == {"connected_clients": "1", "maxclients": "32", "blocked_clients": "0"}
        assert first["Memory"] == {"used_memory": "0", "maxmemory": str(MEMORY_MAX),
                                   "maxmemory_policy": "noeviction"}
        saving = {"loading": "0", "persistence_enabled": "0", "rdb_changes_since_last_save": "0",
                  "rdb_bgsave_in_progress": "0", "rdb_last_save_time": "0", "rdb_last_bgsave_status": "ok"}
        assert first["Persistence"] == saving, first
        assert first["Keyspace"] == {} and first["Stats"]["expired_keys"] == "0"

        def grown(field):
            return int(report(c, "stats")["Stats"][field]) - int(first["Stats"][field])

        c[0].sendall(frame("PING") * 10)
        assert [receive(c[1]) for _ in range(10)] == [b"+PONG"] * 10
        assert grown("total_commands_processed") == 11  # with the first INFO, without this one
        with contextlib.ExitStack() as stack:
            for _ in range(31):
                check(stack.enter_context(connect(port)), b"+PONG", "PING")
            assert report(c)["Clients"]["connected_clients"] == "32"
            with connect(port) as extra, contextlib.suppress(ConnectionResetError):
                assert extra[1].read(1) == b""
            assert grown("rejected_connections") == 1 and grown("total_connections_received") == 31
        wait_for(lambda: report(c)["Clients"]["connected_clients"], lambda n: n == "1")

        # Sizes add up to the memory in use, across databases and types.
        rng, keys = random.Random(17), []
        for db in (0, 3, 15):
            check(c, b"+OK", "SELECT", db)
            for i in range(20):
                key = b"%d" % i * rng.randint(1, 9)
                check(c, b"+OK", "SET", key, rng.randbytes(rng.randrange(3000)))
                keys.append((db, key))
            check(c, b":2", "HSET", "hash", "a", 1, "b", LARGEST[:db * 1000])
            check(c, b":2", "ZADD", "zset", 1, "a", 2, "b")
            check(c, b":1", "EXPIRE", "hash", 900)
            check(c, b"+OK", "SET", "gone", "x" * 99, "PX", 30)
            keys += [(db, b"hash"), (db, b"zset")]
        time.sleep(0.06)
        counts = {"db%d" % db: "keys=%d,expires=1" % (len({k for d, k in keys if d == db}))
                  for db in (0, 3, 15)}
        assert report(c, "keyspace")["Keyspace"] == counts, (report(c, "keyspace"), counts)
        check(c, b":%s" % counts["db15"].split(",")[0][5:].encode(), "DBSIZE")
        assert grown("expired_keys") == 0  # nothing has looked for them yet
        for db in (0, 3, 15):
            check(c, b"+OK", "SELECT", db)
            check(c, None, "MEMORY", "USAGE", "gone")
        assert grown("expired_keys") == 3
        total = 0
        for db, key in set(keys):
            check(c, b"+OK", "SELECT", db)
            size = request(c, "memory", "Usage", key)
            check(c, size, "MEMORY", "USAGE", key, "samples", 5)
            total += int(size[1:])
        assert report(c)["Memory"]["used_memory"] == str(total), total
        check(c, b"+OK", "SET", "k" * 11, "v" * 100)
        check(c, b":120", "MEMORY", "USAGE", "k" * 11)  # 8 + 11 + 100, aligned
        assert report(c)["Persistence"] == saving | {"rdb_changes_since_last_save": "1"}

        arity, unknown = b"-ERR wrong number of arguments", b"-ERR unknown command"
        syntax, number = b"-ERR syntax error", b"-ERR value is not an integer or out of range"
        for want, *args in [(arity,), (arity, "USAGE"), (unknown, "DOCTOR"), (unknown, "USAGX", "k"),
                            (syntax, "USAGE", "k", "SAMPLES"), (syntax, "USAGE", "k", "SAMPLEX", 1),
                            (syntax, "USAGE", "k", "SAMPLES", -1), (number, "USAGE", "k", "SAMPLES", "x"),
                            (syntax, "USAGE", "k", "SAMPLES", 1, 2)]:
            check(c, want, "MEMORY", *args)


def logs(port):
    # Needs a fresh server: the whole log is compared.
    expected = (b"movkv: no writable /data, keys live in memory only\n"
                b"movkv: no password set, every client has full access\n"
                b"movkv: ready on port 6379\n")
    with connect(port) as c:
        check(c, b"+OK", "SET", "secret", "value")
        check(c, b"$value", "GET", "secret")
        error(c, "INCR", "secret")
        # RESP3 clients probe for maintenance notifications on connect.
        hello_id(request(c, "HELLO", 3), 3)
        for name in ("MAINT_NOTIFICATIONS", "maint_notifications", "Maint_Notifications"):
            check(c, b"-ERR unknown command", "client", name, "ON", "moving-endpoint-type", "internal-ip")
        check(c, b"+PONG", "PING")
        for name in (b"MAINT_NOTIFICATIONSX", b"MAINT_NOTIFICATIONX", b"MAINT\x7fNOTIFICATIONS"):
            check(c, b"-ERR unknown command", "CLIENT", name, "secret")
            expected += b"movkv: unknown command CLIENT " + name.replace(b"\x7f", b"?") + b"\n"
        for name, shown in [
                ("NOSUCH", b"NOSUCH"), ("x", b"x"), ("", b""), ("a b~", b"a b~"),
                (b"A\r\nmovkv: forged\x1b[2J\x7f\x80\xff", b"A??movkv: forged?[2J???"),
                ("n" * 32, b"n" * 32), ("m" * 33, b"m" * 32),
                (LARGEST, b"?" * 32)]:
            check(c, b"-ERR unknown command", name, "secret")
            expected += b"movkv: unknown command " + shown + b"\n"
        # Of the arguments, only a subcommand may appear in the log.
        check(c, b"-ERR unknown command", "CONFIG", "S\nT" + "x" * 40, "secret")
        expected += b"movkv: unknown command CONFIG S?T" + b"x" * 29 + b"\n"
        check(c, b"+PONG", "PING")
    for _ in range(50):
        actual = container_log(port)
        if len(actual) >= len(expected):
            break
        time.sleep(0.1)
    assert actual == expected, actual
    print("logs OK")
