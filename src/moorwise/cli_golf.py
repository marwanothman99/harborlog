"""Indoor golf simulator bay bookings parser leaves."""

from __future__ import annotations

import argparse

from moorwise.cli_common import (
    booking_leaves,
    choice,
    flag,
    level_choice,
    optional,
    optional_int,
    required_int,
    venue_group,
)


def add_golf_commands(
    commands: argparse._SubParsersAction,  # type: ignore[type-arg]
) -> None:
    golf, add_bay, book_bay = venue_group(
        commands,
        "golf-sim",
        "indoor golf simulator bays",
        unit="bay",
        label="golf simulator bay",
        guests="golfers",
        list_filters=("--status", "--kind"),
    )
    choice(add_bay, "--kind", ["standard", "premium", "tour"], default="standard")
    required_int(add_bay, "--capacity", "--screen-width-cm", "--hourly-cents", "--deposit-cents")
    optional_int(add_bay, "--launch-monitors", default=1)
    optional_int(add_bay, "--spectator-seats", default=0)
    flag(add_bay, "--auto-tee")
    flag(add_bay, "--putting-green")
    optional_int(
        add_bay,
        "--left-handed-sets",
        "--right-handed-sets",
        "--shoe-pairs",
        "--ball-packs-available",
        default=0,
    )
    optional_int(add_bay, "--club-cents", "--shoe-cents", "--ball-pack-cents", default=0)
    choice(
        book_bay,
        "--format",
        ["stroke-play", "match-play", "scramble", "best-ball"],
        default="stroke-play",
    )
    choice(
        book_bay,
        "--purpose",
        ["round", "practice", "coaching", "competition"],
        default="round",
    )
    level_choice(book_bay)
    optional(book_bay, "--coach")
    optional_int(book_bay, "--holes", default=18)
    choice(book_bay, "--tee", ["championship", "regular", "forward"], default="regular")
    optional_int(book_bay, "--slope-rating", default=113)
    optional_int(
        book_bay,
        "--youngest-age",
        "--left-handed-golfers",
        "--left-club-sets-used",
        "--right-club-sets-used",
        "--shoes-used",
        default=0,
    )
    optional_int(book_bay, "--ball-packs-used", default=1)
    flag(book_bay, "--auto-tee-used")
    flag(book_bay, "--putting-green-used")
    booking_leaves(golf, "golf simulator", deposit_label="golf simulator")
