"""Volleyball court bookings parser leaves."""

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


def add_volleyball_commands(
    commands: argparse._SubParsersAction,  # type: ignore[type-arg]
) -> None:
    volleyball, add_court, book_court = venue_group(
        commands,
        "volleyball",
        "volleyball courts",
        unit="court",
        label="volleyball court",
        guests="players",
        list_filters=("--status", "--kind"),
    )
    choice(add_court, "--kind", ["indoor", "beach", "outdoor"], default="indoor")
    choice(
        add_court,
        "--surface",
        ["sprung-wood", "synthetic", "sand", "acrylic"],
        default="synthetic",
    )
    optional_int(add_court, "--net-height-cm", default=243)
    optional_int(add_court, "--ceiling-cm", "--spectator-seats", default=0)
    flag(add_court, "--floodlit")
    optional_int(add_court, "--balls-available", "--knee-pads", "--shoe-pairs", default=0)
    required_int(add_court, "--hourly-cents", "--deposit-cents")
    optional_int(add_court, "--ball-cents", "--knee-pad-cents", "--shoe-cents", default=0)
    choice(book_court, "--format", ["pairs", "triples", "fours", "sixes"], default="sixes")
    choice(
        book_court,
        "--purpose",
        ["match", "practice", "coaching", "tournament"],
        default="match",
    )
    choice(book_court, "--scoring", ["rally-25", "rally-21", "rally-15"], default="rally-25")
    optional_int(book_court, "--best-of", default=3)
    choice(book_court, "--division", ["men", "women", "mixed", "junior"], default="men")
    level_choice(book_court)
    optional(book_court, "--coach")
    optional_int(book_court, "--youngest-age", "--wind-knots", default=0)
    optional_int(book_court, "--balls-used", default=1)
    optional_int(book_court, "--knee-pads-used", "--shoes-used", default=0)
    booking_leaves(volleyball, "volleyball")
