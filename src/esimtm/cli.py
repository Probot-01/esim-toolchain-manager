"""Command-line entry point (placeholder; the real CLI comes later)."""

from __future__ import annotations

import argparse

from esimtm import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="esimtm",
        description="eSim-aware toolchain manager: checks, installs and verifies eSim's tools.",
    )
    parser.add_argument("--version", action="version", version=f"esimtm {__version__}")
    parser.add_subparsers(dest="command", metavar="COMMAND")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
    return 0
