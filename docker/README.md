# Building MovKV

Run Make from the repository root with Docker and Buildx installed. Set `ARCH=amd64` or `ARCH=arm64` to override the host architecture. Outputs go to `dist/<arch>/`.

| Command | Result |
| --- | --- |
| `make archive` | Linux ELF, archive for `docker load` and `size.json` |
| `make both` | Archives for both architectures |
| `make size`, `make inspect`, `make disasm` | Image sizes, ELF headers and disassembly |
| `make run`, `make cli` | Start MovKV and connect from another terminal |
| `make test` | Run the test suite |
| `make test-bench`, `make test-bench-large` | [Benchmark against Redis](../tests/README.md#benchmark) with 100-byte or larger values |

## Tool images

Local builds and CI pull three tags from `imelnichenko/movkv`. `tools-llvm` assembles MovKV, `tools-zopfli` packs the image and `tools-tests` runs the tests. Each tag supports AMD64 and ARM64.

To update the tools, change the versions in their Dockerfiles and run `make test LOCAL_TOOLS=1`. Sign in to Docker Hub and run `make push-tools` on a builder that supports both architectures. This replaces only the three tool tags. Run `make test` to check the published images.
