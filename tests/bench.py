"""Compare GET and SET on disposable MovKV and Redis servers."""
import argparse
import csv
import io
from pathlib import Path
import statistics

from common import TEST_IMAGE, check, connect, container_id, docker, frame, receive, server


def fill(port, keys, value_bytes):
    # Use redis-benchmark's key format so even the first GET is a hit.
    value = b"x" * value_bytes
    with connect(port) as client:
        for start in range(0, keys, 100):
            batch = range(start, min(start + 100, keys))
            client[0].sendall(b"".join(frame("SET", f"key:{i:012}", value) for i in batch))
            for _ in batch:
                assert receive(client[1]) == b"+OK"
        check(client, f":{keys}".encode(), "DBSIZE")


def measure(ident, requests, pipeline, keys, value_bytes):
    # Share the server's loopback interface but keep the client outside its CPU quota.
    output = docker(
        "run", "--rm", "--pull=never", "--network", "container:" + ident,
        "--read-only", "--cap-drop=ALL", "--user=65534:0", TEST_IMAGE,
        "redis-benchmark", "-h", "127.0.0.1", "-p", "6379", "--csv", "-t", "set,get", "-c", "20",
        "-n", str(requests), "-r", str(keys), "-d", str(value_bytes),
        "-P", str(pipeline), "--seed", "1",
    )
    rates = {row["test"]: float(row["rps"]) for row in csv.DictReader(io.StringIO(output))}
    if rates.keys() != {"GET", "SET"}:
        raise ValueError(output)
    return rates


def benchmark(args, writer, value_bytes, keys, pipelines):
    cpu = ("--cpus", "0.25")
    movkv = server(args.arch, options=cpu)
    redis = server(args.arch, image="movkv-redis",
                   options=(*cpu, "--user", "redis", "--tmpfs", "/data:mode=1777"),
                   command=("redis-server", "--save", "", "--appendonly", "no"))
    with movkv as movkv_port, redis as redis_port:
        ports = {"MovKV": movkv_port, "Redis": redis_port}
        idents = {name: container_id(port) for name, port in ports.items()}
        for port in ports.values():
            fill(port, keys, value_bytes)
        for pipeline in pipelines:
            # With a pipeline, 100,000 SETs can finish in under 100 ms.
            requests = args.requests or (100_000 if pipeline == 1 else 1_000_000)
            samples = {name: [] for name in ports}
            for i in range(1, args.runs + 1):
                # Take turns, so a change in CPU speed affects both servers.
                for name in (ports if i % 2 else reversed(ports)):
                    rates = measure(idents[name], requests, pipeline, keys, value_bytes)
                    samples[name].append(rates)
                    for cmd, rps in rates.items():
                        writer.writerow([args.arch, name, value_bytes, keys, pipeline, i, requests, cmd, rps])
            for name, runs in samples.items():
                for cmd in ("GET", "SET"):
                    values = [rates[cmd] for rates in runs]
                    median = statistics.median(values)
                    deviation = max(abs(rate / median - 1) for rate in values)
                    print(f"{name} {cmd} {value_bytes:,} bytes, pipeline {pipeline} ({requests:,} requests): "
                          f"{median:,.0f} requests/s, max deviation {deviation:.1%}")
        for port in ports.values():
            with connect(port) as client:
                check(client, f":{keys}".encode(), "DBSIZE")
                check(client, f":{value_bytes}".encode(), "STRLEN", "key:000000000000")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arch", choices=("arm64", "amd64"))
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--requests", type=int, help="override the request count per command")
    parser.add_argument("--large", action="store_true", help="test 4,000 and 64,000 bytes without pipelining")
    args = parser.parse_args()
    if args.runs < 1 or (args.requests is not None and args.requests < 1):
        parser.error("requests and runs must be positive")

    path = Path("/reports") / ("bench-large.csv" if args.large else "bench.csv")
    with path.open("w", newline="", buffering=1) as file:
        writer = csv.writer(file)
        writer.writerow(["arch", "server", "value_bytes", "keys", "pipeline", "run", "requests", "command", "rps"])
        if args.large:
            benchmark(args, writer, 4_000, 10_000, (1,))
            benchmark(args, writer, 64_000, 1_000, (1,))
        else:
            benchmark(args, writer, 100, 10_000, (1, 16))


if __name__ == "__main__":
    main()
