"""Run one integration suite or all of them against disposable containers."""
import argparse
from pathlib import Path

import auth
import commands
import data_types
import getrandom
import heap
import persistence
import protocol
from common import server
from results import run


def fast(arch):
    with server(arch) as port:
        commands.basic(port)
        commands.names(port)
        protocol.handshake(port)
        protocol.transport(port)


def test_commands(arch):
    with server(arch) as port:
        commands.scanning(port)
        commands.databases(port)
        commands.strings(port)
        commands.basic(port)
        commands.names(port)
        data_types.collections(port)
        data_types.hashes(port)
        data_types.sets(port)
        data_types.lists(port)
        data_types.sorted_options(port)
        data_types.rankings(port)
        commands.edges(port)
        commands.expiration(port)


def test_protocol(arch):
    with server(arch) as port:
        protocol.handshake(port)
        protocol.transport(port)
        protocol.slow_reader(port)
        protocol.batching(port)
    protocol.restarts(arch)


def test_heap(arch):
    with server(arch) as port:
        heap.compaction(port)
        heap.churn(port)
        heap.capacity(port)
    with server(arch) as port:
        heap.memory_limit(port)


def test_auth(arch):
    auth.authentication(arch)


def test_persistence(arch):
    persistence.persistence(arch)


SUITES = {
    "commands": test_commands,
    "protocol": test_protocol,
    "heap": test_heap,
    "auth": test_auth,
    "random": getrandom.random_source,
    "persistence": test_persistence,
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arch", choices=("arm64", "amd64"))
    parser.add_argument("suite", nargs="?", choices=("test", "integration", "fast", *SUITES),
                        default="integration")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    suites = SUITES
    if args.suite == "fast":
        suites = {"fast": fast}
    elif args.suite not in ("test", "integration"):
        suites = {args.suite: suites[args.suite]}
    run(args.arch, suites, args.output)


if __name__ == "__main__":
    main()
