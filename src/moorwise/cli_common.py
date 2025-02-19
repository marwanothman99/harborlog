"""Shared helpers for building the command-line parser.

Each command group lives in its own ``cli_*`` module; these helpers keep
the subcommand wiring (defaults for ``command``/``action``) identical
across all of them.
"""

from __future__ import annotations

import argparse


def subcommand(
    parent: argparse._SubParsersAction,  # type: ignore[type-arg]
    name: str,
    help_text: str,
) -> argparse.ArgumentParser:
    parser: argparse.ArgumentParser = parent.add_parser(name, help=help_text)
    parser.set_defaults(command=name, action="")
    return parser


def list_action(
    parent: argparse._SubParsersAction,  # type: ignore[type-arg]
    name: str,
    help_text: str,
) -> argparse.ArgumentParser:
    """A list leaf: every one accepts ``--limit`` (default 500 rows)."""
    parser: argparse.ArgumentParser = parent.add_parser(name, help=help_text)
    parser.add_argument(
        "--limit", type=int, default=500, help="maximum rows to return (default 500)"
    )
    return parser


def id_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("id", type=int)


def actions(
    parser: argparse.ArgumentParser,
) -> argparse._SubParsersAction:  # type: ignore[type-arg]
    return parser.add_subparsers(dest="action", required=True)
