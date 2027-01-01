# Tool contexts are supplied by docker/docker-bake.hcl.
FROM python-base AS tests
RUN apk add --no-cache libstdc++=15.2.0-r9
COPY --from=redis-env /usr/local/bin/redis-server /usr/local/bin/redis-cli \
    /usr/local/bin/redis-benchmark /usr/local/bin/
COPY --from=docker-cli /usr/bin/docker /usr/bin/
RUN redis-server --version && redis-cli --version && redis-benchmark --version && docker --version

FROM --platform=$BUILDPLATFORM llvm AS compile
COPY src/ src/
ARG TARGETARCH
RUN set -eu; \
    case "$TARGETARCH" in \
        arm64) target=aarch64-linux-gnu ;; \
        amd64) target=x86_64-linux-gnu ;; \
        *) echo "Unsupported architecture: $TARGETARCH" >&2; exit 1 ;; \
    esac; \
    echo "--target=$target -c -Isrc src/server.S -o server.o" > compile.rsp; \
    clang-23 @compile.rsp; \
    llvm-objcopy -j .text -O binary server.o movkv.elf; \
    chmod 555 movkv.elf

FROM scratch AS elf
COPY --from=compile /work/movkv.elf /

# The final ELF has no sections. The object still has labels and the same .text.
FROM compile AS disassemble
RUN llvm-objdump -d server.o > movkv.asm
FROM scratch AS disasm
COPY --from=disassemble /work/movkv.asm /

FROM compile AS headers
RUN llvm-readelf -h -l movkv.elf > headers.txt
FROM scratch AS inspect
COPY --from=headers /work/headers.txt /

# Only the SPOP fault tests use this executable. It never enters the archive.
FROM compile AS test-build
COPY tests/getrandom.inc src/
RUN clang-23 @compile.rsp -DTEST_GETRANDOM && \
    llvm-objcopy -j .text -O binary server.o movkv

FROM scratch AS test-random
COPY --from=test-build --chmod=0555 /work/movkv /movkv
USER 65534:65534
CMD ["/movkv"]

FROM --platform=$BUILDPLATFORM packager AS pack
COPY docker/pack.py ./
COPY --from=elf /movkv.elf out/
ARG TARGETARCH
RUN python3 pack.py "$TARGETARCH" out/movkv.elf "out/movkv-$TARGETARCH.tar.gz"

FROM scratch AS archive
COPY --from=pack /work/out/ /
