"""Shared helpers for building the command-line parser.

Each command group lives in its own ``cli_*`` module; these helpers keep
the subcommand wiring (defaults for ``command``/``action``) and the
argument shapes identical across all of them. Argument helpers take
several option names at once so a leaf's whole interface reads as a
short table, in the order the options are declared:

- ``required`` / ``required_int``: ``--name`` options that must be given.
- ``optional``: text options defaulting to ``""`` (absent means unset).
- ``optional_int``: integer options defaulting to ``0`` unless a
  different ``default`` is passed, or a name carries its own
  (``"--halves=2 --half-minutes=45"``).
- ``flag``: boolean ``store_true`` switches.
- ``choice`` / ``required_choice``: options restricted to a value list.

Several names may also ride in one space-separated string
(``"--brooms-used --shoes-used"``), so a leaf with many options
of one shape declares them as one table row instead of a quoted
list; the options are added in the order declared either way.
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


def _names(names: tuple[str, ...]) -> list[str]:
    """Option names declared singly or space-separated in one string."""
    return [name for declared in names for name in declared.split()]


def required(parser: argparse.ArgumentParser, *names: str) -> None:
    for name in _names(names):
        parser.add_argument(name, required=True)


def required_int(parser: argparse.ArgumentParser, *names: str) -> None:
    for name in _names(names):
        parser.add_argument(name, type=int, required=True)


def optional(parser: argparse.ArgumentParser, *names: str) -> None:
    for name in _names(names):
        parser.add_argument(name, default="")


def optional_int(parser: argparse.ArgumentParser, *names: str, default: int = 0) -> None:
    for declared in _names(names):
        name, equals, value = declared.partition("=")
        parser.add_argument(name, type=int, default=int(value) if equals else default)


def flag(parser: argparse.ArgumentParser, *names: str) -> None:
    for name in _names(names):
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
    article: str = "",
) -> None:
    """The shared venue booking tail: list/show/cancel/complete,
    optional deposit settlement, invoice with ``--due``, and report.

    The article derives from the label (``an`` before a vowel)
    unless a family declares its own.
    """
    article = article or ("an" if label[:1] in "aeiou" else "a")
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
    deposits: bool = True,
) -> VenueGroup:
    """The shared venue command shell: add/list/show/status/book.

    Every bookable venue declares the same five leaves around its
    own options -- ``add-<unit>`` with ``--code``/``--name`` and the
    hourly rate and deposit every venue table carries (the gym,
    which takes no deposit, declares ``deposits=False``), the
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
    required_int(add, "--hourly-cents --deposit-cents" if deposits else "--hourly-cents")
    venues = list_action(group, plural or f"{unit}s", f"list {plural_label or label + 's'}")
    if list_filters:
        optional(venues, *list_filters)
    id_leaf(group, f"show-{unit}", f"show one {label}")
    status_leaf(group, f"{unit}-status", f"set {status_label or label} status")
    book = group.add_parser("book", help=f"book {article} {label}")
    required_int(book, f"--{unit}", "--customer", f"--{guests}", *book_required_ints)
    required(book, "--starts", "--ends")
    return VenueGroup(group, add, book)


class Leaf:
    """One parser leaf with its option helpers bound to it.

    A venue family's own parser module declares only its add and
    book options; binding the shared helpers to the leaf keeps
    that declaration a short table (``add.choice(...)``,
    ``book.optional_int(...)``) instead of importing every helper
    by name in every family module. The wrapped parser stays
    available for anything the helpers do not cover.
    """

    def __init__(self, parser: argparse.ArgumentParser) -> None:
        self.parser = parser

    def choice(self, name: str, choices: Sequence[str], *, default: str | None = None) -> None:
        choice(self.parser, name, choices, default=default)

    def required_int(self, *names: str) -> None:
        required_int(self.parser, *names)

    def optional(self, *names: str) -> None:
        optional(self.parser, *names)

    def optional_int(self, *names: str, default: int = 0) -> None:
        optional_int(self.parser, *names, default=default)

    def flag(self, *names: str) -> None:
        flag(self.parser, *names)

    def match_choices(
        self,
        formats: Sequence[str],
        divisions: Sequence[str],
        *,
        format_default: str,
        division_default: str,
    ) -> None:
        """The match-sport booking choices together, in order:
        format, purpose, division and level."""
        self.choice("--format", formats, default=format_default)
        self.purpose_choice()
        self.choice("--division", divisions, default=division_default)
        self.level_choice()

    def level_choice(self) -> None:
        level_choice(self.parser)

    def purpose_choice(self) -> None:
        purpose_choice(self.parser)


class VenueLeaves(NamedTuple):
    """A venue shell whose add/book leaves carry bound helpers."""

    actions: Subparsers
    add: Leaf
    book: Leaf


def venue_leaves(
    commands: Subparsers,
    command: str,
    help_text: str,
    *,
    unit: str,
    label: str,
    guests: str = "guests",
    plural: str = "",
    plural_label: str = "",
    book_required_ints: Sequence[str] = (),
) -> VenueLeaves:
    """The venue shell of :func:`venue_group`, with bound leaves.

    Families whose parser module is only the add/book options use
    this form; the shared booking tail still takes ``actions``.
    """
    group = venue_group(
        commands,
        command,
        help_text,
        unit=unit,
        label=label,
        guests=guests,
        plural=plural,
        plural_label=plural_label,
        book_required_ints=book_required_ints,
    )
    return VenueLeaves(group.actions, Leaf(group.add), Leaf(group.book))


def sport_leaves(
    commands: Subparsers,
    command: str,
    unit: str,
    *,
    guests: str = "players",
    plural: str = "",
    book_required_ints: Sequence[str] = (),
    dimensions: bool = False,
) -> VenueLeaves:
    """The venue shell for a match-sport family, labels derived.

    A sport command names its venue after itself -- ``korfball``
    courts, ``field-hockey`` pitches -- so the help text, label
    and plural label derive from the command and unit instead of
    being spelled out in every parser module; only the party
    noun and an irregular plural are declared where they differ.
    The shared booking tail rides along too: a sport family adds
    only its own add/book options, never another action, so the
    tail's leaves land in the same order the family used to
    declare them in after its options. A family whose venue is
    a measured rectangle declares ``dimensions=True`` for the
    shared ``--capacity --length-cm --width-cm`` add options.
    """
    name = command.replace("-", " ")
    group = venue_leaves(
        commands,
        command,
        f"{name} {plural or unit + 's'}",
        unit=unit,
        label=f"{name} {unit}",
        guests=guests,
        plural=plural,
        plural_label=f"{name} {plural or unit + 's'}",
        book_required_ints=book_required_ints,
    )
    if dimensions:
        group.add.required_int("--capacity --length-cm --width-cm")
    booking_leaves(group.actions, name)
    return group
