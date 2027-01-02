# MovKV

MovKV is a key-value server written in assembly that calls the Linux kernel directly. It keeps strings, hashes, lists, sets and sorted sets in memory, saves them to a volume and supports a subset of Redis commands, so `redis-cli` works with it.

| | Size |
| --- | ---: |
| The file you are reading | 20.0 KB |
| **[MovKV image](https://hub.docker.com/r/imelnichenko/movkv), ARM64 (x86-64)** | **14.2 KB (13.7 KB)** |
| `redis:8-alpine` image | 34,400 KB |

Image sizes are compressed and include the manifest and config. MovKV uses Zopfli at build time to compress its single layer in gzip format.

- **No libc.** MovKV uses 32 Linux system calls, invoking them directly with `syscall` on x86-64 and `svc` on ARM64.
- **No base image.** The image contains one executable of 24–25 KB and an empty directory for data. It has no shell, package manager or libraries.
- **Made for a container.** It runs as an unprivileged user on a read-only file system, saves its data on `docker stop` and needs less than 1 MB of memory for a small store.

MovKV holds up to 65,536 keys and 256 MiB of data, with a limit of 64 KiB per value. It is experimental and has no TLS, so passwords and data travel unencrypted. Keep it on a trusted network.

## Run

Add the service and its volume to `compose.yaml`.

```yaml
services:
  movkv:
    image: imelnichenko/movkv
    read_only: true
    cap_drop: [ALL]
    ports:
      - 127.0.0.1:6379:6379
    volumes:
      - movkv-data:/data

volumes:
  movkv-data:
```

Other services connect to `movkv:6379`. Omit `ports` if only those services need access. With the port published, try it from the host.

```sh
docker compose up -d movkv
redis-cli PING
redis-cli SET greeting hello
redis-cli GET greeting
```

The replies are `PONG`, `OK` and `hello`.

To require a password or change how often MovKV saves, add the settings you need to the service.

```yaml
    environment:
      MOVKV_PASSWORD: ${MOVKV_PASSWORD}  # Nonempty password from .env. Omit this line for open access
      MOVKV_SAVE_INTERVAL: 5             # Seconds after the first change (default 5)
```

MovKV saves pending changes on `docker stop` without waiting for the timer. A crash can lose changes since the last completed snapshot. Without a volume, keys live in memory only.

MovKV logs startup, save failures and unknown commands, except the `CLIENT MAINT_NOTIFICATIONS` check that some clients send on connect.

## Commands

Only the commands below are available. MovKV has no transactions, Lua scripts, Pub/Sub, streams or blocking commands.

MovKV supports RESP2 and RESP3. As in Redis, connections start in RESP2 and `HELLO 3` switches to RESP3. Client libraries can do this for you, and `redis-cli` does it with `-3`.

If `MOVKV_PASSWORD` is set, log in within 10 seconds with `AUTH password` or `HELLO 3 AUTH default password`.

| Command | Result |
| --- | --- |
| `AUTH [username] password` | `OK` on success. The only username is `default`. |
| `CLIENT SETINFO attribute value` | `OK`. MovKV accepts library details without storing them. |
| `CLIENT SETNAME name` | `OK`. MovKV accepts the name without storing it. |
| `CONFIG GET parameter [parameter ...]` | Only `databases` is available. Its value is 16. The pattern `*` also matches it. |
| `DBSIZE` | The number of keys in the selected database. |
| `DECR key` | Subtracts 1 from a 64-bit integer and returns the result. A missing key starts at 0. |
| `DECRBY key amount` | Subtracts a 64-bit integer and returns the result. A missing key starts at 0. |
| `DEL key [key ...]` | The number of keys deleted. |
| `EXISTS key [key ...]` | The number of keys that exist. A repeated key counts again. |
| `EXPIRE key seconds` | 1 if the expiration was set, or 0 if the key is missing. Zero or a negative time deletes the key. |
| `GET key` | The value, or nil. |
| `GETDEL key` | The value, or nil. Deletes the key. |
| `GETEX key [EX seconds \| PX milliseconds]` | The value, or nil. Sets a new expiration, if given. |
| `HDEL key field [field ...]` | The number of fields deleted. Deleting the last field deletes the key. |
| `HELLO [version [AUTH username password] [SETNAME name]]` | Switches to RESP2 or RESP3 if a version is given. Returns the server name and version, the protocol and the connection ID. MovKV accepts the client name without storing it. |
| `HEXISTS key field` | 1 if the field exists, otherwise 0. |
| `HGET key field` | The field value, or nil if the field or key is missing. |
| `HGETALL key` | All fields and their values, as alternating names and values in RESP2 or a map in RESP3. |
| `HINCRBY key field amount` | Adds a 64-bit integer to the field and returns the result. A missing field starts at 0. |
| `HKEYS key` | All field names, or an empty array. |
| `HLEN key` | The number of fields, or 0 if the key is missing. |
| `HMGET key field [field ...]` | Values in request order, with nil for missing fields. |
| `HSET key field value [field value ...]` | The number of new fields. Existing fields are updated. |
| `HSETNX key field value` | 1 if the field was created, or 0 if it already exists. |
| `HVALS key` | All field values, or an empty array. |
| `INCR key` | Adds 1 to a 64-bit integer and returns the result. A missing key starts at 0. |
| `INCRBY key amount` | Adds a 64-bit integer and returns the result. A missing key starts at 0. |
| `INFO [section ...]` | All sections, or only the named ones. See [Monitoring](#monitoring). |
| `LLEN key` | The number of elements, or 0 if the key is missing. |
| `LPOP key [count]` | Removes elements from the front and returns them. Without a count, one element or nil. |
| `LPUSH key element [element ...]` | The new length after adding elements to the front one by one. |
| `LRANGE key start stop` | The elements between two positions, or an empty array. Positions count from 0, or from -1 at the end, and include both ends. |
| `LTRIM key start stop` | `OK`. Keeps only the elements in this range. If none are left, the key is deleted. |
| `MEMORY USAGE key [SAMPLES count]` | How many bytes the key contributes to `used_memory`, or nil if it is missing. Nothing is sampled, so the count has no effect. |
| `MGET key [key ...]` | Strings in request order, with nil for missing keys and non-string values. |
| `MSET key value [key value ...]` | `OK`. Stores all the values or none. The keys do not expire. |
| `PERSIST key` | 1 if an expiration was removed, otherwise 0. |
| `PEXPIRE key milliseconds` | Like `EXPIRE`, in milliseconds. |
| `PING [message]` | `PONG`, or the message. |
| `PTTL key` | The remaining milliseconds, -1 without expiration, -2 if the key is missing. |
| `QUIT` | `OK`, then closes the connection. |
| `RPOP key [count]` | Removes elements from the end and returns them. Without a count, one element or nil. |
| `RPUSH key element [element ...]` | The new length after adding elements to the end one by one. |
| `SADD key member [member ...]` | The number of new members. |
| `SCAN cursor [MATCH pattern] [COUNT count] [TYPE type]` | The next cursor and some of the keys in the selected database. Start with cursor 0 and stop when it comes back. `COUNT` is the number of slots to check, 10 by default and 1,024 at most. Patterns work as in Redis and can have up to 1,024 bytes. |
| `SCARD key` | The number of members, or 0 if the key is missing. |
| `SELECT index` | Switches this connection to a database from 0 to 15. New connections start in 0. |
| `SET key value [NX \| XX] [EX seconds \| PX milliseconds \| KEEPTTL]` | `OK`. `NX` only creates a key and `XX` only replaces one, otherwise the reply is nil. Without `EX`, `PX` or `KEEPTTL`, the key does not expire. |
| `SISMEMBER key member` | 1 if the set has the member, otherwise 0. |
| `SMEMBERS key` | All members, as an array in RESP2 or a set in RESP3. |
| `SPOP key [count]` | Removes random members and returns them as an array in RESP2 or a set in RESP3. Without a count, one member or nil. |
| `SREM key member [member ...]` | The number of members removed. Removing the last member deletes the key. |
| `STRLEN key` | The length of the value in bytes, or 0 if the key is missing. |
| `TTL key` | The remaining seconds, -1 without expiration, -2 if the key is missing. |
| `TYPE key` | `string`, `hash`, `list`, `set`, `zset`, or `none` if the key is missing. |
| `ZADD key [NX \| XX] [GT \| LT] [CH] [INCR] score member [score member ...]` | Counts new members. `CH` also counts score changes. `INCR` takes one pair and returns the new score or nil if a condition fails. |
| `ZCARD key` | The number of members, or 0 if the key is missing. |
| `ZCOUNT key min max` | The number of members in the score range. Prefix a bound with `(` to exclude it. |
| `ZINCRBY key amount member` | Adds to the member's score and returns it. A missing member starts at 0. |
| `ZPOPMAX key [count]` | Removes members with the highest scores and returns each with its score. |
| `ZPOPMIN key [count]` | Removes members with the lowest scores and returns each with its score. |
| `ZRANGE key start stop [BYSCORE \| BYLEX] [REV] [LIMIT offset count] [WITHSCORES]` | Members in the requested range, or an empty array. `LIMIT` requires `BYSCORE` or `BYLEX`. `BYLEX` cannot be combined with `WITHSCORES`. |
| `ZRANK key member` | The position by ascending score, starting at 0, or nil if the member or key is missing. |
| `ZREM key member [member ...]` | The number of members removed. Removing the last member deletes the key. |
| `ZREMRANGEBYRANK key start stop` | The number of members removed. Ranks work as in `ZRANGE`. |
| `ZREMRANGEBYSCORE key min max` | The number of members removed. Bounds work as in `ZCOUNT`. |
| `ZREVRANGE key start stop [WITHSCORES]` | Members by descending rank, starting with the highest score. |
| `ZREVRANK key member` | The position by descending score, starting at 0, or nil if the member or key is missing. |
| `ZSCORE key member` | The score, or nil if the member or key is missing. |

### Sorted sets

MovKV accepts signed decimal scores, scientific notation with exponents from −324 to 324, and `±inf`. It uses decimal arithmetic and returns normalized decimal text. Redis uses binary64, so precision, rounding and formatting can differ.

RESP2 encodes scores as bulk strings and RESP3 as doubles. For `WITHSCORES` and for `ZPOPMIN` or `ZPOPMAX` with a count, RESP2 alternates members and scores in a flat array. RESP3 returns an array of `[member, score]` pairs. Without a count, both pop commands return `[member, score]` or `[]` in either protocol.

### Examples

```sh
# Update a session without extending its lifetime.
redis-cli SET session active EX 60
redis-cli SET session updated XX KEEPTTL

# Read two fields from a profile.
redis-cli HSET profile name Ada city Kyiv
redis-cli HMGET profile name city

# Queue two jobs and take the oldest one.
redis-cli RPUSH jobs job:1 job:2
redis-cli LPOP jobs

# Check whether a user is online.
redis-cli SADD online user:1 user:2
redis-cli SISMEMBER online user:2

# Show the top ten players with their scores.
redis-cli ZADD leaderboard 10 Ada 12.5 Grace
redis-cli ZREVRANGE leaderboard 0 9 WITHSCORES
```

## Monitoring

`INFO` uses Redis field names and formatting.

| Section | Fields |
| --- | --- |
| `Server` | `server_name` is `movkv`. `redis_version` is 6.2.0, for clients that check compatibility. |
| `Clients` | `connected_clients` and the limit, `maxclients`. |
| `Memory` | `used_memory` is the size of all records, the sum of `MEMORY USAGE` for every key plus expired keys that still take up room. `maxmemory` is the limit. |
| `Persistence` | `persistence_enabled` is 0 without a volume. `rdb_changes_since_last_save` is 1 while there are unsaved changes, not their number. `rdb_last_save_time` is a Unix time, or 0 if nothing was saved yet. `rdb_last_bgsave_status` is `ok` or `err`. |
| `Stats` | Connections, commands, rejected connections and expired keys since the start. An expired key counts once the server drops it. |
| `Keyspace` | For each database with keys, how many there are and how many of them expire. |

Replies, `DBSIZE` and `Keyspace` skip expired keys right away, but `used_memory` counts them until a command looks them up or a write needs the room. They never cause an `OOM` error.

`used_memory` excludes space reserved for reuse and client buffers. After a large reply, one client's buffers can use about 1 MB until the client disconnects.

`redis-cli` can also analyze the store with `--bigkeys`, `--memkeys` and `--keystats`, and watch it with `--stat`.

## Limits

| | Maximum |
| --- | ---: |
| One string or packed collection | **64 KiB** |
| One key | 256 bytes |
| Live records including headers and alignment | **256 MiB** |
| Number of keys | 65,536 |
| Databases | 16, sharing the limits on keys and data |
| Connections | 32 |
| One request | 68 KiB and 16 arguments including the command |

- Writing an oversized key or value fails with `ERR key or value too large`.
- If a write needs more room than is available, it fails with `OOM store is full`. MovKV only evicts expired keys.
- An oversized request triggers `ERR Protocol error` and closes the connection.
- With all 32 connections in use, MovKV closes new ones immediately. It drops unreachable clients after about 90 seconds and clients that miss the 10-second login deadline. Other idle connections stay open.

A refused write leaves the old value in place. Commands that update multiple entries apply all their changes together.

Each collection occupies one key. The **64 KiB limit** covers its contents and 16 bytes per entry.

- **Hashes** store the field name and value.
- **Lists and sets** store the element or member. About 2,700 entries of 8 bytes fit in one key.
- **Sorted sets** store each member and the decimal text of its score.

The **16-argument limit** includes the command name, keys and options.

- `DEL`, `EXISTS` and `MGET` accept up to **15 keys**.
- `HDEL`, `HMGET`, `LPUSH`, `RPUSH`, `SADD` and `SREM` accept up to **14 fields, elements or members**.
- `HSET`, `MSET` and plain `ZADD` accept up to **7 pairs**.

Expiration applies to the whole key. Collection updates keep the existing TTL. `MSET` and `SET` replace any type and clear its TTL, unless `SET` has `EX`, `PX` or `KEEPTTL`.

The limits are fixed when the image is built.

## Inside

A `GET` hashes the key to select a bucket, then searches its chain of slots. Each slot points to a heap record containing the key and value. To save a snapshot, MovKV walks the slots in order and writes each live record to a temporary file.

```text
   Clients (TCP 6379)          Save timer or shutdown
            │                             │
            ▼                             ▼
┌───────────────── epoll event loop ──────────────────┐
│     RESP parser                  Snapshot writer    ├──► /data/movkv.tmp
│           │                             ▲           │
│           ▼                             │           │
│   Command handlers                      │           │
└───────────┬─────────────────────────────┼───────────┘
            │                             │
┌───────────┼─────── Memory arena ────────┼───────────┐
│           ▼                             │           │
│      Hash index ──► Key slots ──► Heap records      │
└─────────────────────────────────────────────────────┘
```

- **One source, two architectures.** Both targets share command handlers. [src/amd64](src/amd64) and [src/arm64](src/arm64) specialize key hashing, command dispatch, collection scans and byte copying for each CPU. Each version hashes keys in 8-byte chunks, or byte by byte for shorter keys.
- **No linker.** `elf.inc` contains a handwritten ELF header. Clang assembles the source and `llvm-objcopy` extracts the finished executable.
- **One event loop.** A single thread uses `epoll` to handle client sockets, shutdown signals and the save timer. A pending login deadline limits how long the loop waits for events.
- **Pipelining.** Clients can send several commands without waiting for replies. MovKV can read them together, execute them in order and batch small replies. When `GET` returns a value of 16 KiB or more, MovKV ends the batch and uses `sendmsg` to send the value directly from the heap along with any buffered replies.
- **Command dispatch.** MovKV checks three-letter commands and `PING` directly. For other commands, the first two letters and the length of the name select one of 32 groups to search.
- **One block of memory.** The server reserves its address space once at startup. The kernel adds pages as they are used. MovKV returns unused heap pages when the store shrinks and releases each client's buffer pages on disconnect. This works with pages of 4, 16 and 64 KiB.
- **Packed collections.** Each collection fits in a single record. Lookups and updates scan its entries.
- **Expiration.** A lookup removes an expired key and treats it as missing. When a write needs space, MovKV skips the scan for expired keys until the earliest possible expiration time.
- **Compaction.** When unused record space exceeds half the live data plus 32 KiB, MovKV starts moving live records together. It scans about 256 KiB at a time, finishing the current record before checking for ready clients. A write that reaches the end of the heap can wait for compaction to finish.
- **Safe snapshots.** Requests wait while MovKV writes the temporary file. A child process then adds a checksum, syncs the file and renames it to `/data/movkv.db`. On shutdown the server completes these steps itself. If the checksum is missing or invalid at startup, the server refuses to start and leaves the file alone.
- **A fast clock.** MovKV reads the monotonic clock on demand and reuses the timestamp for the rest of the current event. It calls `clock_gettime` through the kernel's vDSO and falls back to a system call if the function is unavailable or fails.

See [Building MovKV](docker/README.md) and [Tests and benchmarks](tests/README.md).

## Compared with Redis

Both servers ran in Docker Desktop on an Apple M1 Max (ARM64) with saving disabled and a limit of **a quarter of a CPU core** each. The table shows medians of five paired `redis-benchmark` runs with 20 clients and 10,000 keys (1,000 for 64,000-byte values).

| Requests per second | MovKV | Redis 8.6.2 | MovKV / Redis |
| --- | ---: | ---: | ---: |
| GET, 100 bytes | 62,700 | 47,800 | 1.31× |
| SET, 100 bytes | 65,500 | 48,700 | 1.34× |
| GET, 100 bytes, pipeline of 16 | 722,000 | 294,000 | **2.45×** |
| SET, 100 bytes, pipeline of 16 | 845,000 | 278,000 | **3.04×** |
| GET, 4,000 bytes | 49,600 | 38,500 | 1.29× |
| SET, 4,000 bytes | 52,400 | 41,800 | 1.26× |
| GET, 64,000 bytes | 20,300 | 17,500 | 1.17× |
| SET, 64,000 bytes | 19,400 | 3,500 | **5.54×** |

Ratios use the unrounded medians. These figures are approximate and vary by hardware and workload.

The client used loopback and alternated which server ran first. Each run sent 100,000 requests per command (1,000,000 with pipelining). The largest deviation from a median was 17.7% with pipelining and 13.5% without. See [benchmark instructions](tests/README.md#benchmark).

| Private memory | MovKV | Redis 8.6 |
| --- | ---: | ---: |
| Empty | **0.02 MB** | 10.0 MB |
| 1,000 keys of 100 bytes | **0.3 MB** | 10.2 MB |
| 10,000 keys of 100 bytes | **1.7 MB** | 11.4 MB |
| 10,000 keys of 1,000 bytes | **10.7 MB** | 20.8 MB |
| 10,000 keys of 4,000 bytes | **40.7 MB** | 52.0 MB |
| 16,000 keys of 4,000 bytes | **65.0 MB** | 77.2 MB |
| 1,000 keys of 64,000 bytes | **64.2 MB** | 76.7 MB |

## License

[MIT](LICENSE)
