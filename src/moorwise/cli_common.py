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
from typing import TYPE_CHECKING, NamedTuple

LEVELS = ("beginner", "intermediate", "advanced", "all-levels")

# The subparsers action every command group registers into; the
# private argparse type is named exactly once, here. It is not
# subscriptable at runtime, so the parameterised form is typing-only.
if TYPE_CHECKING:
    Subparsers = argparse._SubParsersAction[argparse.ArgumentParser]
else:
    Subparsers = argparse._SubParsersAction


def subcommand(
    parent: Subparsers,
    name: str,
    help_text: str,
) -> argparse.ArgumentParser:
    parser: argparse.ArgumentParser = parent.add_parser(name, help=help_text)
    parser.set_defaults(command=name, action="")
    return parser


def list_action(
    parent: Subparsers,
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
    parent: Subparsers,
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
) -> Subparsers:
    return parser.add_subparsers(dest="action", required=True)


def status_leaf(
    parent: Subparsers,
    name: str,
    help_text: str,
    choices: Sequence[str] = ("available", "maintenance", "closed"),
) -> argparse.ArgumentParser:
    """An id leaf followed by a positional ``status`` choice."""
    parser = id_leaf(parent, name, help_text)
    choice(parser, "status", choices)
    return parser


def booking_leaves(
    parent: Subparsers,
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


def level_choice(parser: argparse.ArgumentParser) -> None:
    """The shared class-level option, defaulting to all levels."""
    choice(parser, "--level", LEVELS, default="all-levels")


def purpose_choice(parser: argparse.ArgumentParser) -> None:
    """The shared match-sport purpose option, defaulting to a match."""
    choice(parser, "--purpose", ["match", "practice", "coaching", "tournament"], default="match")


class VenueGroup(NamedTuple):
    """The parsers a venue family fills with its own options."""

    actions: Subparsers
    add: argparse.ArgumentParser
    book: argparse.ArgumentParser


def venue_group(
    commands: Subparsers,
    command: str,
    help_text: str,
    *,
    unit: str,
    label: str,
    guests: str = "guests",
    plural_label: str = "",
    plural: str = "",
    status_label: str = "",
    list_filters: Sequence[str] = ("--status", "--kind"),
    book_required_ints: Sequence[str] = (),
) -> VenueGroup:
    """The shared venue command shell: add/list/show/status/book.

    Every bookable venue declares the same five leaves around its
    own options -- ``add-<unit>`` with ``--code``/``--name``, the
    venue list with its filters, ``show-<unit>``, ``<unit>-status``
    and ``book`` with the venue, customer, party size and window --
    so they are declared once here and the family adds only its
    specific options to the returned add/book parsers, then the
    shared booking tail via :func:`booking_leaves`. The venue list
    filters by ``--status`` and ``--kind`` unless ``list_filters``
    says otherwise (an empty tuple for no filters).
    """
    group = actions(subcommand(commands, command, help_text))
    article = "an" if label[:1] in "aeiou" else "a"
    add = group.add_parser(f"add-{unit}", help=f"add {article} {label}")
    required(add, "--code", "--name")
    venues = list_action(group, plural or f"{unit}s", f"list {plural_label or label + 's'}")
    if list_filters:
        optional(venues, *list_filters)
    id_leaf(group, f"show-{unit}", f"show one {label}")
    status_leaf(group, f"{unit}-status", f"set {status_label or label} status")
    book = group.add_parser("book", help=f"book {article} {label}")
    required_int(book, f"--{unit}", "--customer", f"--{guests}", *book_required_ints)
    required(book, "--starts", "--ends")
    return VenueGroup(group, add, book)
