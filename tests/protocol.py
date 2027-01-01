"""Client handshake, RESP framing, backpressure and connection lifecycle."""
import contextlib
import subprocess
import time

from common import TEST_IMAGE, LARGEST, REQUEST, check, connect, docker, frame, receive, wait_for


def transport(port):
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


def batching(port):
    # Replies to one pipeline share a buffer. Order and closing must survive.
    ping = frame("PING")
    for tail, last in [(frame("QUIT"), b"+OK"), (b"*1\r\n!", b"-ERR Protocol error")]:
        with connect(port) as c:
            c[0].sendall(ping * 3 + tail + ping)
            assert [receive(c[1]) for _ in range(4)] == [b"+PONG"] * 3 + [last]
            assert c[1].read(1) == b""
    with connect(port) as c:
        for size in (16383, 16384, 16385):
            data = LARGEST[:size]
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
