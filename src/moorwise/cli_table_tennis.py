"""Table tennis hall bookings parser leaves."""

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


def add_table_tennis_commands(
    commands: argparse._SubParsersAction,  # type: ignore[type-arg]
) -> None:
    table_tennis, add_hall, book_hall = venue_group(
        commands,
        "table-tennis",
        "table tennis halls",
        unit="hall",
        label="table tennis hall",
        guests="players",
        list_filters=("--status", "--kind"),
    )
    choice(add_hall, "--kind", ["indoor", "outdoor"], default="indoor")
    choice(add_hall, "--floor", ["sprung-wood", "synthetic", "concrete"], default="synthetic")
    optional_int(add_hall, "--tables", default=1)
    optional_int(add_hall, "--spectator-seats", default=0)
    flag(add_hall, "--air-conditioned")
    optional_int(add_hall, "--bat-sets", "--shoe-pairs", "--balls-available", "--robots", default=0)
    required_int(add_hall, "--hourly-cents", "--deposit-cents")
    optional_int(
        add_hall, "--bat-cents", "--ball-cents", "--shoe-cents", "--robot-cents", default=0
    )
    optional_int(book_hall, "--tables-used", default=1)
    choice(book_hall, "--format", ["singles", "doubles"], default="singles")
    choice(
        book_hall,
        "--purpose",
        ["match", "practice", "coaching", "tournament"],
        default="match",
    )
    choice(book_hall, "--scoring", ["games-11", "games-21"], default="games-11")
    optional_int(book_hall, "--best-of", default=5)
    level_choice(book_hall)
    optional(book_hall, "--coach", "--umpire")
    optional_int(book_hall, "--youngest-age", default=0)
    choice(book_hall, "--ball-type", ["plastic", "celluloid"], default="plastic")
    optional_int(book_hall, "--wind-knots", default=0)
    optional_int(book_hall, "--bats-used", "--shoes-used", "--robots-used", default=0)
    optional_int(book_hall, "--balls-used", default=1)
    booking_leaves(table_tennis, "table tennis")
