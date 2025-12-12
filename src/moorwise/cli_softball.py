"""Softball diamond bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import (
    Subparsers,
    booking_leaves,
    choice,
    flag,
    level_choice,
    optional,
    optional_int,
    required_int,
    venue_group,
)


def add_softball_commands(commands: Subparsers) -> None:
    softball, add_diamond, book_diamond = venue_group(
        commands,
        "softball",
        "softball diamonds",
        unit="diamond",
        label="softball diamond",
        guests="players",
    )
    choice(add_diamond, "--kind", ["slow-pitch", "fast-pitch", "youth"], default="slow-pitch")
    required_int(add_diamond, "--capacity", "--base-distance-m", "--fence-distance-m")
    choice(add_diamond, "--surface", ["grass", "turf", "clay"], default="grass")
    optional_int(add_diamond, "--spectator-seats", default=0)
    flag(add_diamond, "--floodlit")
    flag(add_diamond, "--scoreboard")
    flag(add_diamond, "--backstop")
    optional_int(add_diamond, "--dugouts", default=2)
    optional_int(
        add_diamond, "--bat-sets", "--glove-pairs", "--helmet-sets", "--balls-available", default=0
    )
    required_int(add_diamond, "--hourly-cents", "--deposit-cents")
    optional_int(
        add_diamond, "--bat-cents", "--glove-cents", "--helmet-cents", "--ball-cents", default=0
    )
    choice(
        book_diamond,
        "--format",
        ["ten-a-side", "nine-a-side", "batting-practice"],
        default="ten-a-side",
    )
    choice(
        book_diamond,
        "--purpose",
        ["match", "practice", "coaching", "tournament"],
        default="match",
    )
    choice(book_diamond, "--division", ["men", "women", "mixed", "junior"], default="mixed")
    level_choice(book_diamond)
    optional(book_diamond, "--coach", "--umpire", "--scorekeeper")
    optional_int(book_diamond, "--innings", default=7)
    optional_int(book_diamond, "--youngest-age", "--wind-knots", default=0)
    choice(book_diamond, "--ball-size", ["11-inch", "12-inch"], default="12-inch")
    optional_int(book_diamond, "--bats-used", "--gloves-used", "--helmets-used", default=0)
    optional_int(book_diamond, "--balls-used", default=1)
    booking_leaves(softball, "softball")
