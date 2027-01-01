"""Client handshake, RESP framing, backpressure and connection lifecycle."""
import contextlib
import socket
import struct
import subprocess
import time

from common import (TEST_IMAGE, LARGEST, REQUEST, check, connect, docker, frame, hello_id,
                    receive, report, request, wait_for)


def handshake(port):
    # What client libraries and database tools send when they connect.
    arity, unknown = b"-ERR wrong number of arguments", b"-ERR unknown command"
    databases = [b"$databases", b"$16"]
    with connect(port) as c:
        for reply, *args in [
                (b"+OK", "CLIENT", "SETNAME", "app"),
                (b"+OK", "client", "setinfo", "LIB-NAME", "jedis"),
                (b"+OK", "Client", "SetInfo", "lib-ver", "1.0"),
                (arity, "CLIENT"), (arity, "CLIENT", "SETNAME"),
                (arity, "CLIENT", "SETNAME", "a", "b"),
                (arity, "CLIENT", "SETINFO", "LIB-NAME"),
                (unknown, "CLIENT", "KILL", "x"), (unknown, "CLIENT", "SETNAMX", "x"),
                (unknown, "CLIENT", "SETINFX", "a", "b"), (unknown, "CLIENX", "SETNAME", "x"),
                (databases, "CONFIG", "GET", "databases"),
                (databases, "config", "get", "DataBases"),
                (databases, "CONFIG", "GET", "*"),
                (databases, "CONFIG", "GET", "save", "databases"),
                ([], "CONFIG", "GET", "save"), ([], "CONFIG", "GET", ""),
                ([], "CONFIG", "GET", "x"), ([], "CONFIG", "GET", "databasex"),
                ([], "CONFIG", "GET", "dataXases"), ([], "CONFIG", "GET", "a", "b"),
                (arity, "CONFIG"), (arity, "CONFIG", "GET"),
                (unknown, "CONFIG", "SET", "databases", "2"),
                (unknown, "CONFIG", "GEX", "databases"), (unknown, "CONFIX", "GET", "*")]:
            check(c, reply, *args)
        check(c, b"+PONG", "PING")

    with connect(port) as c, connect(port) as other:
        ident = hello_id(request(c, "hElLo"), 2)
        assert hello_id(request(other, "HELLO", 2), 2) != ident
        check(c, b"+OK", "SELECT", 5)
        check(c, b"+OK", "SET", "hello-key", "v")
        # Switch immediately, even when older replies are waiting in the same buffer.
        c[0].sendall(frame("GET", "missing") + frame("HELLO", 3, "SeTnAmE", "app", "auth", "default", "")
                     + frame("MGET", "hello-key", "missing") + frame("HELLO"))
        assert receive(c[1]) is None
        assert hello_id(receive(c[1]), 3) == ident
        assert receive(c[1]) == [b"$v", b"_"]
        assert hello_id(receive(c[1]), 3) == ident
        check(other, None, "GET", "missing")
        check(other, databases, "CONFIG", "GET", "databases")
        check(c, {b"$databases": b"$16"}, "CONFIG", "GET", "databases")
        check(c, {}, "CONFIG", "GET", "missing")
        check(c, b"=txt:" + request(other, "INFO", "server")[1:], "INFO", "server")
        check(c, b"=txt:", "INFO", "nosuch")
        for version in (-1, 0, 1, 4, 2**63 - 1):
            check(c, b"-NOPROTO unsupported protocol version", "HELLO", version)
        for version in ("", "03", "three", b"2\0", 2**63):
            check(c, b"-ERR Protocol version is not an integer or out of range", "HELLO", version)
        for args in [("AUTH",), ("AUTH", "default"), ("SETNAME",), ("SETNAMX", "x"), ("other",)]:
            check(c, b"-ERR syntax error", "HELLO", 2, *args)
        check(c, b"_", "GET", "missing")
        for name in ("a b", b"x\0\r\n\xff"):  # ignored, as in CLIENT SETNAME
            check(c, b"+OK", "CLIENT", "SETNAME", name)
            assert hello_id(request(c, "HELLO", 3, "SETNAME", name), 3) == ident
        c[0].sendall(frame("HELLO", 2, "SETNAME", "") + frame("GET", "missing"))
        assert hello_id(receive(c[1]), 2) == ident
        assert receive(c[1]) is None
        check(c, b":1", "DEL", "hello-key")
        assert hello_id(request(c, "HELLO", 3), 3) == ident
    with connect(port) as fresh:
        assert hello_id(request(fresh, "HELLO"), 2) != ident


def transport(port):
    with connect(port) as slow, connect(port) as other:
        msg = frame("SET", b"key\x00", b"\r\n$*\xff")
        for chunk in (msg[:1], msg[1:12], msg[12:-1]):
            slow[0].sendall(chunk)
            check(other, None, "GET", b"key\x00")
        slow[0].sendall(msg[-1:] + frame("GET", b"key\x00") + frame("PING")[:2])
        assert receive(slow[1]) == b"+OK"
        assert receive(slow[1]) == b"$\r\n$*\xff"
        slow[0].sendall(frame("PING")[2:])
        assert receive(slow[1]) == b"+PONG"
        check(other, b":1", "DEL", b"key\x00")

        # Split every byte of the compact 3-letter command prefix. A PING
        # before the fragment makes the server process it before the tail.
        for args, reply in [(("SeT", b"\0", b""), b"+OK"), (("GET", b"\0"), b"$")]:
            msg = frame(*args)
            for cut in range(1, 15):
                slow[0].sendall(frame("PING") + msg[:cut])
                assert receive(slow[1]) == b"+PONG"
                slow[0].sendall(msg[cut:])
                assert receive(slow[1]) == reply
        slow[0].sendall(b"*02\r\n$03\r\nget\r\n$1\r\n\0\r\n")
        assert receive(slow[1]) == b"$"
        check(other, b":1", "DEL", b"\0")

        # Both sockets increment the same counter in pipelines > 8 KiB.
        pipeline = frame("INCR", "shared") * 500
        for client in (slow, other):
            client[0].sendall(pipeline)
        replies = [int(receive(c[1])[1:]) for c in (slow, other) for _ in range(500)]
        assert sorted(replies) == list(range(1, 1001))
        check(other, b"$1000", "GET", "shared")
        check(other, b"+OK", "QUIT")
        assert other[1].read(1) == b""

    # The limit counts the whole encoded frame. Keep the next frame in the same
    # write to exercise the exact point where the input buffer rolls over.
    overhead = len(frame("PING", b"x" * REQUEST)) - REQUEST
    for size in (REQUEST - 1, REQUEST, REQUEST + 1):
        body = b"x" * (size - overhead)
        msg = frame("PING", body)
        assert len(msg) == size
        with connect(port) as c:
            if size > REQUEST:
                c[0].sendall(msg)
                assert receive(c[1]) == b"-ERR Protocol error"
                with contextlib.suppress(ConnectionResetError):
                    assert c[1].read(1) == b""
            else:
                c[0].sendall(msg + frame("PING"))
                assert receive(c[1]) == b"$" + body
                assert receive(c[1]) == b"+PONG"

    for bad in [b"PING\r\n", b"*0\r\n", b"*17\r\n", b"*1\r\n$-1\r\n",
                b"*\r\n", b"*1\r!$4\r\nPING\r\n", b"*1\r\n$\r\n",
                b"*2\r\n$3\r\nGET-\n", b"*3\r\n$3\r\nSET\r!",
                b"*1\r\n$4\r\nPING!!", b"*999999999", b"*1\r\n$69632\r\n" + b"x" * (REQUEST - 12)]:
        with connect(port) as c:
            c[0].sendall(bad)
            assert receive(c[1]) == b"-ERR Protocol error"
            assert c[1].read(1) == b""
    with connect(port) as c:
        check(c, b"+PONG", "PING")


def slow_reader(port):
    # Queue several MiB of replies before reading any. The second connection
    # must stay usable, and queued replies keep their own per-client state.
    with connect(port) as slow, connect(port) as other:
        value = bytes(range(256)) * 16
        check(slow, b"+OK", "SET", "blob", value)
        slow[0].sendall(frame("GET", "blob") * 1536)
        time.sleep(0.05)
        check(other, b"+PONG", "PING")
        for _ in range(1536):
            assert receive(slow[1]) == b"$" + value
        check(slow, b":1", "DEL", "blob")

    # Force backpressure on sendmsg, then overwrite the borrowed bytes from
    # a second client. Each response must contain one complete generation.
    with connect(port) as slow, connect(port) as other:
        old, new = LARGEST, LARGEST[::-1]
        check(other, b"+OK", "SET", "blob", old)
        slow[0].sendall((frame("PING") + frame("GET", "blob")) * 192)
        assert receive(slow[1]) == b"+PONG"
        time.sleep(0.05)
        check(other, b"+OK", "SET", "blob", new)
        updated = False
        for i in range(192):
            if i:
                assert receive(slow[1]) == b"+PONG"
            reply = receive(slow[1])
            if reply == b"$" + new:
                updated = True
            else:
                assert not updated and reply == b"$" + old
        check(slow, b"$" + new, "GET", "blob")
        check(other, b":1", "DEL", "blob")

    # GETDEL lends the bytes of a record that is already dead. Reuse that memory
    # while the replies wait.
    with connect(port) as slow, connect(port) as other:
        values, size = [bytes([i]) * 65536 for i in range(96)], request(other, "DBSIZE")
        for i, value in enumerate(values):
            check(other, b"+OK", "SET", "blob%d" % i, value)
        slow[0].sendall(b"".join(frame("GETDEL", "blob%d" % i) for i in range(96)))
        assert receive(slow[1]) == b"$" + values[0]
        time.sleep(0.05)
        for i in range(200):
            check(other, b"+OK", "SET", "new%d" % (i % 20), LARGEST[:65536 - i * 16])
        for value in values[1:]:
            assert receive(slow[1]) == b"$" + value
        check(other, b":0", "EXISTS", *("blob%d" % i for i in range(0, 96, 7)))
        for i in range(20):
            check(other, b":1", "DEL", "new%d" % i)
        check(other, size, "DBSIZE")


def disconnect_during_reply(port):
    with connect(port) as other:
        def clients():
            return int(report(other, "clients")["Clients"]["connected_clients"])

        # Exercise both direct GET and buffered MGET. Read only the start of
        # the first large response, then reset the socket with data outstanding.
        for command, prefix in [(("GET", "blob"), b""), (("MGET", "blob", "blob"), b"*2\r\n")]:
            check(other, b"+OK", "SET", "blob", LARGEST)
            with connect(port) as slow:
                slow[0].setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
                slow[0].setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
                slow[0].sendall(frame(*command) * 192)
                start = prefix + b"$65536\r\n" + LARGEST[:128]
                assert slow[1].read(len(start)) == start
                check(other, b"+PONG", "PING")
            wait_for(clients, lambda n: n == 1)
            check(other, b"+OK", "SET", "blob", LARGEST[::-1])
            with connect(port) as fresh:
                check(fresh, b"+PONG", "PING")
                check(fresh, b"$" + LARGEST[::-1], "GET", "blob")
        check(other, b":1", "DEL", "blob")


def batching(port):
    # Replies to one pipeline share a buffer. Order and closing must survive.
    ping = frame("PING")
    for tail, last in [(frame("QUIT"), b"+OK"), (b"*1\r\n!", b"-ERR Protocol error")]:
        with connect(port) as c:
            c[0].sendall(ping * 3 + tail + ping)
            assert [receive(c[1]) for _ in range(4)] == [b"+PONG"] * 3 + [last]
            assert c[1].read(1) == b""
    with connect(port) as c:
        big, value = b"m" * (REQUEST - 40), LARGEST
        check(c, b"+OK", "SET", "big", value)
        c[0].sendall((frame("PING", big) + frame("GET", "big") * 2 + ping) * 2)
        for _ in range(2):
            assert receive(c[1]) == b"$" + big
            for _ in range(2):
                assert receive(c[1]) == b"$" + value
            assert receive(c[1]) == b"+PONG"
        check(c, b":1", "DEL", "big")
        for size in (16383, 16384, 16385):
            data = value[:size]
            c[0].sendall(ping + frame("PING", data) + ping)
            assert [receive(c[1]) for _ in range(3)] == [b"+PONG", b"$" + data, b"+PONG"]
        # Separate small writes used to wait 40 ms for a delayed ACK.
        start = time.monotonic()
        for _ in range(50):
            c[0].sendall(ping * 16)
            assert [receive(c[1]) for _ in range(16)] == [b"+PONG"] * 16
        assert time.monotonic() - start < 1, "pipelined replies are delayed"


def restarts(arch):
    # Another container owns the network, as in a Kubernetes pod, so connections in
    # TIME_WAIT outlive the server.
    def run(*args):
        return docker("run", "-d", "--pull=never", *args)

    def logged(ident):
        return subprocess.run(["docker", "logs", ident], check=True, capture_output=True).stderr

    network = run("--init", "-p", "127.0.0.1::6379", TEST_IMAGE, "sleep", "300")
    idents = [network]
    try:
        port = int(docker("port", network, "6379/tcp").rsplit(":", 1)[1])
        options = ("--init", "--read-only", "--cap-drop=ALL", "--platform", "linux/" + arch,
                   "--network", "container:" + network, "movkv:" + arch)
        ident = run(*options)
        idents.append(ident)
        for generation in range(1, 4):
            wait_for(lambda: logged(ident), lambda log: log.count(b"ready on port") == generation)
            with connect(port) as c:
                check(c, b"+OK", "QUIT")  # the server closes first and keeps TIME_WAIT
                assert c[1].read() == b""
            docker("restart", ident)
        wait_for(lambda: logged(ident), lambda log: log.count(b"ready on port") == 4)
        # A port that is really taken stays an error, and the log says so.
        second = run(*options)
        idents.append(second)
        assert docker("wait", second) == "1"
        assert logged(second).endswith(b"movkv: cannot listen on port 6379\n"), logged(second)
        with connect(port) as c:
            check(c, b"+PONG", "PING")

            # The kernel probes an idle connection, in case the other side is gone. Timer 2
            # is the one for that, with its hundredths of a second left in hexadecimal.
            def timers():
                rows = [line.split() for line in docker("exec", network, "cat", "/proc/net/tcp").splitlines()]
                return [row[5].split(":") for row in rows if row[1].endswith(":18EB") and row[3] == "01"]

            (_, left), = wait_for(timers, lambda found: [kind for kind, _ in found] == ["02"])
            assert 0 < int(left, 16) <= 6000, left
    finally:
        for ident in reversed(idents):
            docker("rm", "-f", ident)
    print("restarts OK")
