"""Command line entry point."""

import argparse
from collections.abc import Sequence

from car_market import __version__


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="car-market")
    parser.add_argument("--version", action="version", version=f"car-market {__version__}")
    parser.parse_args(argv)
    parser.print_help()
    return 0
