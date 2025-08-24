"""Climbing wall bookings parser leaves."""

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


def add_climbing_commands(
    commands: argparse._SubParsersAction,  # type: ignore[type-arg]
) -> None:
    climbing = actions(subcommand(commands, "climbing", "climbing walls"))
    add_wall = climbing.add_parser("add-wall", help="add a climbing wall")
    required(add_wall, "--code", "--name")
    choice(add_wall, "--kind", ["boulder", "top-rope", "lead", "mixed"], default="mixed")
    required_int(add_wall, "--capacity", "--height-cm", "--routes")
    required_int(add_wall, "--hourly-cents", "--deposit-cents")
    optional_int(add_wall, "--auto-belays", "--harness-sets", "--shoe-pairs", default=0)
    optional_int(add_wall, "--harness-cents", "--shoe-cents", default=0)
    walls = list_action(climbing, "walls", "list climbing walls")
    optional(walls, "--status", "--kind")
    id_leaf(climbing, "show-wall", "show one climbing wall")
    status_leaf(climbing, "wall-status", "set climbing wall status")
    book_wall = climbing.add_parser("book", help="book a climbing wall")
    required_int(book_wall, "--wall", "--customer", "--climbers")
    required(book_wall, "--starts", "--ends")
    choice(book_wall, "--discipline", ["boulder", "top-rope", "lead"], default="boulder")
    choice(
        book_wall,
        "--level",
        ["beginner", "intermediate", "advanced", "all-levels"],
        default="all-levels",
    )
    optional(book_wall, "--instructor")
    optional_int(book_wall, "--youngest-age", default=0)
    optional_int(book_wall, "--routes-used", default=1)
    optional_int(book_wall, "--auto-belays-used", "--harnesses-used", "--shoes-used", default=0)
    booking_leaves(climbing, "climbing")
