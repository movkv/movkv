"""Run one integration suite or all of them against disposable containers."""
import argparse
from functools import partial
from pathlib import Path

import auth
import commands
import data_types
import getrandom
import heap
import memory
import monitoring
import persistence
import protocol
import redis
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
        protocol.disconnect_during_reply(port)
        protocol.batching(port)
    protocol.restarts(arch)


def test_redis(arch):
    with server(arch) as port:
        redis.compare_redis(port)
        redis.cli(port)
        redis.tools(port)


def test_heap(arch):
    with server(arch) as port:
        heap.compaction(port)
        heap.churn(port)
        heap.capacity(port)
    with server(arch) as port:
        heap.memory_limit(port)
    with server(arch) as port:
        heap.forced_compaction(port)


def test_monitoring(arch):
    with server(arch) as port:
        monitoring.logs(port)
    with server(arch) as port:
        monitoring.info(port)
        monitoring.monitoring(port)


def test_auth(arch):
    auth.authentication(arch)
    auth.silent_clients(arch)


def test_persistence(arch):
    persistence.save_interval(arch)
    persistence.save_status(arch)
    persistence.disconnect_during_save(arch)
    persistence.failed_commits(arch)
    persistence.random_restarts(arch)
    persistence.persistence(arch)


SUITES = {
    "commands": test_commands,
    "protocol": test_protocol,
    "redis": test_redis,
    "heap": test_heap,
    "monitoring": test_monitoring,
    "auth": test_auth,
    "random": getrandom.random_source,
    "persistence": test_persistence,
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arch", choices=("arm64", "amd64"))
    parser.add_argument("suite", nargs="?", choices=("test", "integration", "memory", "fast", *SUITES),
                        default="integration")
    parser.add_argument("--rounds", type=int, default=8)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    suites = {"memory": partial(memory.memory, rounds=args.rounds), **SUITES}
    if args.suite == "integration":
        suites = SUITES
    elif args.suite == "fast":
        suites = {"fast": fast}
    elif args.suite != "test":
        suites = {args.suite: suites[args.suite]}
    run(args.arch, suites, args.output)


if __name__ == "__main__":
    main()
