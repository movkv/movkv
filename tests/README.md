# Tests

You need Make and Docker with Buildx. Run `make test-fast` for a quick check, `make test` for the host architecture or `make test-both` for ARM64 and AMD64. [GitHub Actions](../.github/workflows/test.yml) runs the same suite on native runners on each push and pull request.

Tests and benchmarks use the Docker socket to start disposable servers on random loopback ports. Enable host networking in Docker Desktop. Logs and JUnit XML go to `dist/<arch>/tests/`. GitHub Actions keeps the available reports, executable, archive and size information for seven days, including after a test failure.

`make test-integration` runs all suites except the repeated memory checks. To run one suite, use the corresponding command below.

- `make test-auth` covers `AUTH` and `HELLO AUTH`, invalid credentials, malformed options, login deadlines and misspelled or empty settings.
- `make test-commands` covers command names, integer limits, binary data, expiration, type errors and sorted set ordering.
- `make test-heap` covers random operations checked against a model, overlapping moves, forced compaction at the end of the heap, full stores and reuse of expired keys.
- `make test-monitoring` checks the logs, every `INFO` section and the sum of key sizes against reported memory use.
- `make test-persistence` checks the default save interval, overrides and invalid settings. It covers full disks, disconnects during a save, mixed record sizes, a full store, repeated restarts with random changes, a kill under load, offline expiration and damaged files with and without a valid checksum. Tests force `fsync` and `renameat` to fail and check that the previous snapshot stays byte-for-byte intact and loads again.
- `make test-protocol` covers `HELLO`, switching RESP versions in a pipeline, connection isolation, restarts, fragmentation, malformed requests, the exact 68 KiB limit, slow readers and disconnects during large replies.
- `make test-random` checks that `SPOP` keeps the set and its TTL on failure. A separate test image simulates short reads, interruptions and a zero-byte return from `getrandom`.
- `make test-redis` compares MovKV with Redis in both RESP2 and RESP3. Each protocol gets the same 56 checks and 100,000 random commands across the five data types. The suite also checks 1,500 random `SCAN` patterns and runs `redis-cli -3` and the analysis modes of `redis-cli`.

## Memory over time

`make test` includes eight rounds of memory checks. Run them separately with `make test-memory` or use `make test-memory MEMORY_ROUNDS=100` for a longer run.

The test keeps one server running. Eight clients fill their request and reply buffers, disconnect and repeat. The test then repeatedly edits all five data types, returning to the same five records each time. It also adds 8 MiB at a time and removes the extra data by deleting keys, shrinking values or letting keys expire and looking them up.

Each checkpoint verifies the key count and exact value of `used_memory`. A separate container reads `Anonymous` plus `Swap` from the server's `/proc/1/smaps_rollup`. After disconnects and compaction, the process must use at most 512 KiB above its initial warm baseline. This allows for heap space kept for reuse, page rounding and working buffers.

## Benchmark

Run on the native architecture. To reproduce the throughput table in the [README](../README.md#compared-with-redis), run `make test-bench BENCH_RUNS=5` and `make test-bench-large BENCH_RUNS=5`.

| Target | Value size in bytes | Preloaded keys | Pipeline depth | Requests per command |
| --- | ---: | ---: | ---: | ---: |
| `test-bench` | 100 | 10,000 | 1 | 100,000 |
| `test-bench` | 100 | 10,000 | 16 | 1,000,000 |
| `test-bench-large` | 4,000 | 10,000 | 1 | 100,000 |
| `test-bench-large` | 64,000 | 1,000 | 1 | 100,000 |

Each value size starts with fresh MovKV and Redis containers, persistence disabled and a limit of 0.25 CPU per server. The test runner uses the published port only for setup and verification. A separate `redis-benchmark` container shares the server's network namespace and runs 20 clients on `127.0.0.1:6379` outside the server's CPU quota.

Each target runs once by default. Set `BENCH_RUNS` to repeat the measurements or `BENCH_REQUESTS` to override the request count per command. The runner prints the median and maximum deviation from it for each `GET` and `SET` case. It saves individual runs to `bench.csv` and `bench-large.csv` in `dist/<arch>/tests/`.

`redis-benchmark` may warn that it cannot fetch the server configuration. MovKV only exposes `databases` through `CONFIG GET`. The GET and SET measurements still run.
