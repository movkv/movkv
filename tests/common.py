"""Docker fixtures, RESP client and assertions shared by the test suites."""
import contextlib
import json
import socket
import subprocess
import tempfile
import time
import uuid

TEST_IMAGE = "movkv-tests"
LIMIT = 65536  # keys in a full store
MEMORY_MAX = 256 * 1024 * 1024  # bytes of live records
LARGEST = bytes(range(256)) * 256  # 64 KiB, the longest value
REQUEST = 69632  # bytes in the longest request
LOCKED = b"-NOAUTH Authentication required."


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


@contextlib.contextmanager
def test_volume():
    volume = "movkv-test-" + uuid.uuid4().hex
    docker("volume", "create", volume)
    try:
        yield volume
    finally:
        docker("volume", "rm", "-f", volume)


@contextlib.contextmanager
def server(arch, volume=None, stop=False, env=(), options=(), image="movkv", command=()):
    # Without stop the server is killed, as in a crash.
    name = image + ":" + arch
    ident = docker("run", "-d", "--init", "--read-only", "--cap-drop=ALL",
                   "--pull=never", "--platform", "linux/" + arch,
                   *(["-v", volume + ":/data"] if volume else []),
                   *(arg for item in env for arg in ("-e", item)), *options,
                   "-p", "127.0.0.1::6379", name, *command)
    try:
        port = int(docker("port", ident, "6379/tcp").rsplit(":", 1)[1])
        for attempt in range(50):
            try:
                with connect(port) as conn:
                    assert request(conn, "PING") in (b"+PONG", LOCKED)
                break
            except OSError:
                if attempt == 49:
                    raise
                time.sleep(0.1)
        yield port
        if stop:
            docker("stop", ident)
            assert docker("inspect", "-f", "{{.State.ExitCode}}", ident) == "0"
    finally:
        docker("rm", "-f", ident)


@contextlib.contextmanager
def connect(port):
    with socket.create_connection(("127.0.0.1", port), timeout=5) as conn:
        # Otherwise the end of a large request can wait 40 ms for a delayed ACK.
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        with conn.makefile("rb") as stream:
            yield conn, stream


def frame(*args):
    items = [v if isinstance(v, bytes) else str(v).encode() for v in args]
    return b"*%d\r\n" % len(items) + b"".join(
        b"$%d\r\n" % len(v) + v + b"\r\n" for v in items
    )


def receive(stream):
    line = stream.readline(9000)
    if not line.endswith(b"\r\n"):
        raise ConnectionError(f"Truncated reply: {line[:80]!r}")
    line = line[:-2]
    if line == b"$-1":
        return None
    if line == b"*-1":  # a nil array, kept apart from nil
        return line
    if line.startswith((b"*", b"%", b"~")):
        count = int(line[1:])
        assert 0 <= count <= 16384
        if line.startswith(b"*"):
            return [receive(stream) for _ in range(count)]
        if line.startswith(b"%"):
            items = {receive(stream): receive(stream) for _ in range(count)}
        else:
            items = {receive(stream) for _ in range(count)}
        assert len(items) == count
        return items
    if line.startswith((b"$", b"=")):
        length = int(line[1:])
        assert 0 <= length <= REQUEST
        data = stream.read(length + 2)
        assert len(data) == length + 2 and data[-2:] == b"\r\n"
        return line[:1] + data[:-2]
    return line


def request(client, *args):
    conn, stream = client
    conn.sendall(frame(*args))
    return receive(stream)


def check(client, expected, *args):
    actual = request(client, *args)
    assert actual == expected, (str(args)[:100], repr(expected)[:100], repr(actual)[:100])


def hello_id(reply, proto):
    if proto == 2:
        assert isinstance(reply, list) and len(reply) == 14, reply
        reply = dict(zip(reply[::2], reply[1::2]))
    assert isinstance(reply, dict), reply
    ident = reply[b"$id"]
    assert ident.startswith(b":") and int(ident[1:]) > 0, reply
    assert reply == {b"$server": b"$movkv", b"$version": b"$6.2.0", b"$proto": b":%d" % proto,
                     b"$id": ident, b"$mode": b"$standalone", b"$role": b"$master", b"$modules": []}, reply
    return ident


def report(c, *sections):
    # INFO as {section: {field: value}}. Sections are separated by an empty line.
    text = request(c, "INFO", *sections)[1:].decode()
    assert not text or text.endswith("\r\n") and not text.endswith("\r\n\r\n"), text
    result = {}
    for block in filter(None, text.split("\r\n\r\n")):
        title, *lines = block.removesuffix("\r\n").split("\r\n")
        assert title.startswith("# ") and title[2:] not in result, text
        result[title[2:]] = dict(line.split(":", 1) for line in lines)
    return result


def wait_for(read, done):
    for _ in range(80):
        value = read()
        if done(value):
            return value
        time.sleep(0.1)
    raise AssertionError(value)


@contextlib.contextmanager
def fail_syscall(name, code, args=()):
    profile = {"defaultAction": "SCMP_ACT_ALLOW", "syscalls": [
        {"names": [name], "action": "SCMP_ACT_ERRNO", "errnoRet": code, "args": args}]}
    with tempfile.NamedTemporaryFile("w", suffix=".json") as file:
        json.dump(profile, file)
        file.flush()
        yield ["--security-opt", "seccomp=" + file.name]


def scan(c, *options):
    # A full pass. Every page must be [cursor, keys].
    keys, cursor = [], b"0"
    while True:
        cursor, page = request(c, "SCAN", cursor, *options)
        cursor = cursor[1:]
        keys += [k[1:] for k in page]
        if cursor == b"0":
            return keys


def container_id(port):
    running = docker("ps", "--format", "{{.ID}} {{.Ports}}").splitlines()
    ident, = [line.split()[0] for line in running if f":{port}->" in line]
    return ident


def container_log(port):
    return subprocess.run(["docker", "logs", container_id(port)], check=True, capture_output=True).stderr


def error(c, *args):
    result = request(c, *args)
    assert result and result.startswith(b"-ERR"), (str(args)[:80], result)
