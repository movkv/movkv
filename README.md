# MovKV

MovKV is an in-memory key-value server written in assembly for Linux on ARM64 and x86-64. Run `make run` to start it on localhost and `make cli` in another terminal to connect.

## Commands

Only the commands below are available. MovKV has no transactions, Lua scripts, Pub/Sub, streams or blocking commands.

| Command | Result |
| --- | --- |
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
| `INCR key` | Adds 1 to a 64-bit integer and returns the result. A missing key starts at 0. |
| `INCRBY key amount` | Adds a 64-bit integer and returns the result. A missing key starts at 0. |
| `MGET key [key ...]` | Strings in request order, with nil for missing keys. |
| `MSET key value [key value ...]` | `OK`. Stores all the values or none. The keys do not expire. |
| `PERSIST key` | 1 if an expiration was removed, otherwise 0. |
| `PEXPIRE key milliseconds` | Like `EXPIRE`, in milliseconds. |
| `PING [message]` | `PONG`, or the message. |
| `PTTL key` | The remaining milliseconds, -1 without expiration, -2 if the key is missing. |
| `QUIT` | `OK`, then closes the connection. |
| `SCAN cursor [MATCH pattern] [COUNT count] [TYPE type]` | The next cursor and some of the keys in the selected database. Start with cursor 0 and stop when it comes back. `COUNT` is the number of slots to check, 10 by default and 1,024 at most. Patterns work as in Redis and can have up to 1,024 bytes. |
| `SELECT index` | Switches this connection to a database from 0 to 15. New connections start in 0. |
| `SET key value [NX \| XX] [EX seconds \| PX milliseconds \| KEEPTTL]` | `OK`. `NX` only creates a key and `XX` only replaces one, otherwise the reply is nil. Without `EX`, `PX` or `KEEPTTL`, the key does not expire. |
| `STRLEN key` | The length of the value in bytes, or 0 if the key is missing. |
| `TTL key` | The remaining seconds, -1 without expiration, -2 if the key is missing. |
| `TYPE key` | `string`, or `none` if the key is missing. |

### Examples

```sh
# Update a session without extending its lifetime.
redis-cli SET session active EX 60
redis-cli SET session updated XX KEEPTTL
```

## Limits

| | Maximum |
| --- | ---: |
| One string | **64 KiB** |
| One key | 256 bytes |
| Live records including headers and alignment | **256 MiB** |
| Number of keys | 65,536 |
| Databases | 16, sharing the limits on keys and data |
| Connections | 32 |
| One request | 68 KiB and 16 arguments including the command |

- Writing an oversized key or value fails with `ERR key or value too large`.
- If a write needs more room than is available, it fails with `OOM store is full`. MovKV only evicts expired keys.
- An oversized request triggers `ERR Protocol error` and closes the connection.
- With all 32 connections in use, MovKV closes new ones immediately. It drops unreachable clients after about 90 seconds. Other idle connections stay open.

A refused write leaves the old value in place. Commands that update multiple entries apply all their changes together.

The **16-argument limit** includes the command name, keys and options.

- `DEL`, `EXISTS` and `MGET` accept up to **15 keys**.

The limits are fixed when the image is built.

## Inside

- **One source, two architectures.** The server logic is written once with macros. `amd64.inc` and `arm64.inc` turn them into registers, instructions and system call numbers.
- **No linker.** `elf.inc` contains a handwritten ELF header. Clang assembles the source and `llvm-objcopy` extracts the finished executable.
- **One event loop.** A single thread serves all clients through `epoll`.
- **One block of memory.** The server reserves its address space once at startup. The kernel adds pages as they are used. MovKV returns unused heap pages when the store shrinks and releases each client's buffer pages on disconnect. This works with pages of 4, 16 and 64 KiB.
- **Expiration.** MovKV tracks the earliest possible expiration. When a write needs space, it skips the scan for expired keys until that time.
- **Compaction.** When unused record space exceeds half the live data plus 32 KiB, MovKV starts moving live records together. It scans about 256 KiB at a time, finishing the current record before checking for ready clients. A write that reaches the end of the heap can wait for compaction to finish.
- **A fast clock.** The time comes from the kernel's vDSO, without a system call. If the vDSO is missing, the server falls back to `clock_gettime`.

See [Building MovKV](docker/README.md). Run `make test` to test the host architecture or `make test-both` for both targets.

## License

[MIT](LICENSE)
