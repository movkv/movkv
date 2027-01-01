"""Store capacity, compaction and allocator stress."""

from common import LARGEST, check, connect, frame, receive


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
