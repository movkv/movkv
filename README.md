# MovKV

MovKV is a RESP2 server written in assembly for Linux on ARM64 and x86-64. Run `make run` to start it on localhost and `make cli` in another terminal to connect.

## Commands

Only the commands below are available. MovKV has no transactions, Lua scripts, Pub/Sub, streams or blocking commands.

| Command | Result |
| --- | --- |
| `PING [message]` | `PONG`, or the message. |
| `QUIT` | `OK`, then closes the connection. |

## Inside

- **One source, two architectures.** The server logic is written once with macros. `amd64.inc` and `arm64.inc` turn them into registers, instructions and system call numbers.
- **No linker.** `elf.inc` contains a handwritten ELF header. Clang assembles the source and `llvm-objcopy` extracts the finished executable.
- **One event loop.** A single thread serves all clients through `epoll`.

See [Building MovKV](docker/README.md). Run `make test` to test the host architecture or `make test-both` for both targets.

## License

[MIT](LICENSE)
