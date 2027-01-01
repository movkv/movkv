"""Run one integration suite or all of them against disposable containers."""
import argparse
from pathlib import Path

import protocol
from common import server
from results import run


def fast(arch):
    with server(arch) as port:
        protocol.transport(port)


def test_protocol(arch):
    with server(arch) as port:
        protocol.transport(port)
        protocol.batching(port)
    protocol.restarts(arch)


SUITES = {
    "protocol": test_protocol,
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
