# Tool images run on the build host, including when cross-assembling MovKV.
variable "ARCH" {
  default = "amd64"
}

variable "TOOLS_REPO" {
  default = ""
}

function "tool" {
  params = [name]
  result = TOOLS_REPO == "" ? "target:${name}" : "docker-image://${TOOLS_REPO}:tools-${name}"
}

target "llvm" {
  dockerfile = "docker/llvm/Dockerfile"
}

target "python" {
  dockerfile = "docker/python/Dockerfile"
}

target "docker-cli" {
  dockerfile = "docker/docker-cli/Dockerfile"
}

target "redis" {
  dockerfile = "docker/redis/Dockerfile"
}

target "bench-redis" {
  inherits = ["redis"]
  platforms = ["linux/${ARCH}"]
  tags = ["movkv-redis:${ARCH}"]
  output = ["type=docker"]
}

target "zopfli" {
  dockerfile = "docker/zopfli/Dockerfile"
  contexts = { python-base = "target:python" }
}

target "tests" {
  dockerfile = "docker/Dockerfile"
  target = "tests"
  contexts = {
    python-base = "target:python"
    redis-env   = "target:redis"
    docker-cli  = "target:docker-cli"
  }
}

# Give the runner and its sidecars one local name in either mode.
target "test-image" {
  dockerfile-inline = "FROM test-env"
  contexts = { test-env = tool("tests") }
  tags = ["movkv-tests:latest"]
  output = ["type=docker"]
}

target "_artifact" {
  dockerfile = "docker/Dockerfile"
  contexts = { llvm = tool("llvm") }
  platforms = ["linux/${ARCH}"]
  output = ["type=local,dest=dist/${ARCH}"]
}

target "elf" {
  inherits = ["_artifact"]
  target = "elf"
}

target "archive" {
  inherits = ["_artifact"]
  contexts = { packager = tool("zopfli") }
  target = "archive"
}

target "disasm" {
  inherits = ["_artifact"]
  target = "disasm"
}

target "inspect" {
  inherits = ["_artifact"]
  target = "inspect"
}

target "test-random" {
  inherits = ["_artifact"]
  target = "test-random"
  tags = ["movkv-test-random:${ARCH}"]
  output = ["type=docker"]
}
