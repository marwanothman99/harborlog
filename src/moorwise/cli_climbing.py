"""Climbing wall bookings parser leaves."""

from __future__ import annotations

import argparse

from moorwise.cli_common import (
    booking_leaves,
    choice,
    level_choice,
    optional,
    optional_int,
    required_int,
    venue_group,
)


def add_climbing_commands(
    commands: argparse._SubParsersAction,  # type: ignore[type-arg]
) -> None:
    climbing, add_wall, book_wall = venue_group(
        commands,
        "climbing",
        "climbing walls",
        unit="wall",
        label="climbing wall",
        guests="climbers",
        list_filters=("--status", "--kind"),
    )
    choice(add_wall, "--kind", ["boulder", "top-rope", "lead", "mixed"], default="mixed")
    required_int(add_wall, "--capacity", "--height-cm", "--routes")
    required_int(add_wall, "--hourly-cents", "--deposit-cents")
    optional_int(add_wall, "--auto-belays", "--harness-sets", "--shoe-pairs", default=0)
    optional_int(add_wall, "--harness-cents", "--shoe-cents", default=0)
    choice(book_wall, "--discipline", ["boulder", "top-rope", "lead"], default="boulder")
    level_choice(book_wall)
    optional(book_wall, "--instructor")
    optional_int(book_wall, "--youngest-age", default=0)
    optional_int(book_wall, "--routes-used", default=1)
    optional_int(book_wall, "--auto-belays-used", "--harnesses-used", "--shoes-used", default=0)
    booking_leaves(climbing, "climbing")
