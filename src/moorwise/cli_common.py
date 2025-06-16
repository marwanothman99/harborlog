"""Shared helpers for building the command-line parser.

Each command group lives in its own ``cli_*`` module; these helpers keep
the subcommand wiring (defaults for ``command``/``action``) and the
argument shapes identical across all of them. Argument helpers take
several option names at once so a leaf's whole interface reads as a
short table, in the order the options are declared:

- ``required`` / ``required_int``: ``--name`` options that must be given.
- ``optional``: text options defaulting to ``""`` (absent means unset).
- ``optional_int``: integer options defaulting to ``0`` unless a
  different ``default`` is passed.
- ``flag``: boolean ``store_true`` switches.
- ``choice`` / ``required_choice``: options restricted to a value list.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence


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


def id_leaf(
    parent: argparse._SubParsersAction,  # type: ignore[type-arg]
    name: str,
    help_text: str,
) -> argparse.ArgumentParser:
    """A leaf whose first argument is the integer ``id`` positional."""
    parser: argparse.ArgumentParser = parent.add_parser(name, help=help_text)
    id_argument(parser)
    return parser


def required(parser: argparse.ArgumentParser, *names: str) -> None:
    for name in names:
        parser.add_argument(name, required=True)


def required_int(parser: argparse.ArgumentParser, *names: str) -> None:
    for name in names:
        parser.add_argument(name, type=int, required=True)


def optional(parser: argparse.ArgumentParser, *names: str) -> None:
    for name in names:
        parser.add_argument(name, default="")


def optional_int(parser: argparse.ArgumentParser, *names: str, default: int = 0) -> None:
    for name in names:
        parser.add_argument(name, type=int, default=default)


def flag(parser: argparse.ArgumentParser, *names: str) -> None:
    for name in names:
        parser.add_argument(name, action="store_true")


def choice(
    parser: argparse.ArgumentParser,
    name: str,
    choices: Sequence[str],
    *,
    default: str | None = None,
) -> None:
    if default is None:
        parser.add_argument(name, choices=list(choices))
    else:
        parser.add_argument(name, default=default, choices=list(choices))


def required_choice(parser: argparse.ArgumentParser, name: str, choices: Sequence[str]) -> None:
    parser.add_argument(name, required=True, choices=list(choices))


def positional(parser: argparse.ArgumentParser, name: str) -> None:
    parser.add_argument(name)


def actions(
    parser: argparse.ArgumentParser,
) -> argparse._SubParsersAction:  # type: ignore[type-arg]
    return parser.add_subparsers(dest="action", required=True)


def status_leaf(
    parent: argparse._SubParsersAction,  # type: ignore[type-arg]
    name: str,
    help_text: str,
    choices: Sequence[str] = ("available", "maintenance", "closed"),
) -> argparse.ArgumentParser:
    """An id leaf followed by a positional ``status`` choice."""
    parser = id_leaf(parent, name, help_text)
    choice(parser, "status", choices)
    return parser


def booking_leaves(
    parent: argparse._SubParsersAction,  # type: ignore[type-arg]
    label: str,
    *,
    deposit: bool = True,
    deposit_label: str | None = None,
    report_label: str | None = None,
    article: str = "a",
) -> None:
    """The shared venue booking tail: list/show/cancel/complete,
    optional deposit settlement, invoice with ``--due``, and report."""
    list_action(parent, "list", f"list {label} bookings")
    id_leaf(parent, "show", f"show one {label} booking")
    id_leaf(parent, "cancel", f"cancel {article} {label} booking")
    id_leaf(parent, "complete", f"complete {article} {label} booking")
    if deposit:
        held = deposit_label or label
        id_leaf(parent, "return-deposit", f"return {article} {held} deposit")
        id_leaf(parent, "forfeit-deposit", f"forfeit {article} {held} deposit")
    invoice = id_leaf(parent, "invoice", f"invoice {article} {label} booking")
    required(invoice, "--due")
    parent.add_parser("report", help=f"{report_label or label} report")
