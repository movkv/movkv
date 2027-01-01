ARCH ?= $(shell uname -m | sed -e 's/^aarch64$$/arm64/' -e 's/^x86_64$$/amd64/')
export ARCH := $(ARCH)
ifneq ($(ARCH),arm64)
ifneq ($(ARCH),amd64)
$(error Unsupported ARCH '$(ARCH)'. Choose arm64 or amd64)
endif
endif
PORT ?= 6379
MEMORY_ROUNDS ?= 8
BENCH_RUNS ?= 1
VOLUME ?= movkv-data
REPO ?= imelnichenko/movkv
TAG ?= latest
IMAGE = movkv:$(ARCH)
DIST = dist/$(ARCH)
ARCHIVE = $(DIST)/movkv-$(ARCH).tar.gz
BAKE = docker buildx bake -f docker/docker-bake.hcl

# Use the same published tools locally and in CI. Build from source when
# testing edits to the tool Dockerfiles or bootstrapping a new registry.
ifneq ($(LOCAL_TOOLS),1)
export TOOLS_REPO := $(REPO)
BAKE += --pull
endif

.PHONY: archive elf disasm inspect size both build push load run
archive elf disasm:
	$(BAKE) $@

inspect:
	$(BAKE) inspect
	@cat $(DIST)/headers.txt

size: archive
	@cat $(DIST)/size.json

both:
	$(MAKE) archive ARCH=arm64
	$(MAKE) archive ARCH=amd64

build: both
	docker load -i dist/amd64/movkv-amd64.tar.gz
	docker load -i dist/arm64/movkv-arm64.tar.gz
	docker tag movkv:amd64 $(REPO):$(TAG)-amd64
	docker tag movkv:arm64 $(REPO):$(TAG)-arm64

# One tag that serves both architectures.
push: build
	docker push $(REPO):$(TAG)-amd64
	docker push $(REPO):$(TAG)-arm64
	docker buildx imagetools create -t $(REPO):$(TAG) $(REPO):$(TAG)-amd64 $(REPO):$(TAG)-arm64

load: archive
	docker load -i $(ARCHIVE)

run: load
	docker run --rm --init --read-only --cap-drop=ALL --platform linux/$(ARCH) \
		-e MOVKV_SAVE_INTERVAL -v $(VOLUME):/data -p 127.0.0.1:$(PORT):6379 $(IMAGE)

# Bake links these components directly. Load one only when requested.
.PHONY: llvm python docker-cli redis zopfli cli
llvm python docker-cli redis zopfli:
	$(BAKE) --load --set $@.tags=movkv-$@ $@

TOOLS = llvm zopfli tests
.PHONY: push-tools
push-tools:
	$(BAKE) --set '*.platform=linux/amd64' --set '*.platform=linux/arm64' \
		$(foreach t,$(TOOLS),--set '$(t).tags=$(REPO):tools-$(t)' --set '$(t).output=type=registry') \
		$(TOOLS)

cli: redis
	docker run --rm -it --network=host movkv-redis redis-cli -p $(PORT)

# The tests reach the servers on the ports that Docker publishes on the host.
TEST_RUNNER = docker run --rm --init --network=host \
	-v /var/run/docker.sock:/var/run/docker.sock \
	-v "$(CURDIR)/tests:/work/tests:ro" -v "$(CURDIR)/$(DIST)/tests:/reports" \
	movkv-tests python3

.PHONY: test-image test-random-image test test-both
test-image:
	$(BAKE) test-image

test-random-image:
	$(BAKE) test-random

SUITES = integration fast commands protocol auth heap memory monitoring persistence random redis
.PHONY: $(addprefix test-,$(SUITES))
test test-random test-integration: test-random-image
test $(addprefix test-,$(SUITES)): load test-image
	@mkdir -p $(DIST)/tests
	$(TEST_RUNNER) tests/integration.py $(ARCH) $(patsubst test-%,%,$@) \
		--rounds $(MEMORY_ROUNDS) --output /reports/$@

test-both:
	$(MAKE) test ARCH=arm64
	$(MAKE) test ARCH=amd64

.PHONY: test-bench test-bench-large
test-bench test-bench-large: load test-image
	$(BAKE) bench-redis
	@mkdir -p $(DIST)/tests
	$(TEST_RUNNER) tests/bench.py $(ARCH) $(if $(filter test-bench-large,$@),--large) \
		--runs $(BENCH_RUNS) $(if $(BENCH_REQUESTS),--requests $(BENCH_REQUESTS))

.PHONY: clean
clean:
	rm -rf dist/arm64 dist/amd64
