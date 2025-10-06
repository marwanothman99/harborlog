"""Boxing ring bookings parser leaves."""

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


def add_boxing_commands(
    commands: argparse._SubParsersAction,  # type: ignore[type-arg]
) -> None:
    boxing, add_ring, book_ring = venue_group(
        commands,
        "boxing",
        "boxing rings",
        unit="ring",
        label="boxing ring",
        guests="boxers",
        list_filters=("--status", "--kind"),
    )
    choice(add_ring, "--kind", ["competition", "training", "fitness"], default="training")
    required_int(add_ring, "--capacity", "--size-cm")
    required_int(add_ring, "--hourly-cents", "--deposit-cents")
    optional_int(add_ring, "--ropes", default=4)
    optional_int(add_ring, "--glove-pairs", "--headgear-sets", default=0)
    optional_int(add_ring, "--glove-cents", "--headgear-cents", default=0)
    choice(
        book_ring,
        "--format",
        ["sparring", "bout", "technical", "fitness"],
        default="technical",
    )
    level_choice(book_ring)
    optional(book_ring, "--coach")
    optional_int(book_ring, "--youngest-age", default=0)
    optional_int(book_ring, "--rounds", default=1)
    optional_int(book_ring, "--gloves-used", "--headgear-used", default=0)
    booking_leaves(boxing, "boxing")
