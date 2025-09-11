"""Boxing ring bookings parser leaves."""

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


def add_boxing_commands(
    commands: argparse._SubParsersAction,  # type: ignore[type-arg]
) -> None:
    boxing = actions(subcommand(commands, "boxing", "boxing rings"))
    add_ring = boxing.add_parser("add-ring", help="add a boxing ring")
    required(add_ring, "--code", "--name")
    choice(add_ring, "--kind", ["competition", "training", "fitness"], default="training")
    required_int(add_ring, "--capacity", "--size-cm")
    required_int(add_ring, "--hourly-cents", "--deposit-cents")
    optional_int(add_ring, "--ropes", default=4)
    optional_int(add_ring, "--glove-pairs", "--headgear-sets", default=0)
    optional_int(add_ring, "--glove-cents", "--headgear-cents", default=0)
    rings = list_action(boxing, "rings", "list boxing rings")
    optional(rings, "--status", "--kind")
    id_leaf(boxing, "show-ring", "show one boxing ring")
    status_leaf(boxing, "ring-status", "set boxing ring status")
    book_ring = boxing.add_parser("book", help="book a boxing ring")
    required_int(book_ring, "--ring", "--customer", "--boxers")
    required(book_ring, "--starts", "--ends")
    choice(
        book_ring,
        "--format",
        ["sparring", "bout", "technical", "fitness"],
        default="technical",
    )
    choice(
        book_ring,
        "--level",
        ["beginner", "intermediate", "advanced", "all-levels"],
        default="all-levels",
    )
    optional(book_ring, "--coach")
    optional_int(book_ring, "--youngest-age", default=0)
    optional_int(book_ring, "--rounds", default=1)
    optional_int(book_ring, "--gloves-used", "--headgear-used", default=0)
    booking_leaves(boxing, "boxing")
