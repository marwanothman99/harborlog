"""Spinning studio bookings parser leaves."""

from __future__ import annotations

import argparse

from moorwise.cli_common import (
    actions,
    booking_leaves,
    choice,
    id_leaf,
    list_action,
    optional,
    optional_int,
    required,
    required_int,
    status_leaf,
    subcommand,
)


def add_spinning_commands(
    commands: argparse._SubParsersAction,  # type: ignore[type-arg]
) -> None:
    spinning = actions(subcommand(commands, "spinning", "spinning studios"))
    add_studio = spinning.add_parser("add-studio", help="add a spinning studio")
    required(add_studio, "--code", "--name")
    choice(add_studio, "--kind", ["rhythm", "endurance", "mixed"], default="mixed")
    required_int(add_studio, "--capacity", "--bikes", "--hourly-cents", "--deposit-cents")
    optional_int(add_studio, "--screens", "--fans", "--heart-monitors", "--shoe-pairs", default=0)
    optional_int(add_studio, "--monitor-cents", "--shoe-cents", default=0)
    studios = list_action(spinning, "studios", "list spinning studios")
    optional(studios, "--status", "--kind")
    id_leaf(spinning, "show-studio", "show one spinning studio")
    status_leaf(spinning, "studio-status", "set spinning studio status")
    book_studio = spinning.add_parser("book", help="book a spinning studio")
    required_int(book_studio, "--studio", "--customer", "--riders", "--bikes-used")
    required(book_studio, "--starts", "--ends")
    choice(
        book_studio,
        "--style",
        ["rhythm", "endurance", "hiit", "recovery"],
        default="recovery",
    )
    choice(
        book_studio,
        "--level",
        ["beginner", "intermediate", "advanced", "all-levels"],
        default="all-levels",
    )
    optional(book_studio, "--instructor")
    optional_int(book_studio, "--monitors-used", "--shoes-used", default=0)
    booking_leaves(spinning, "spinning")
