"""Softball diamond bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import Subparsers, booking_leaves, venue_leaves


def add_softball_commands(commands: Subparsers) -> None:
    softball, add_diamond, book_diamond = venue_leaves(
        commands,
        "softball",
        "softball diamonds",
        unit="diamond",
        label="softball diamond",
        guests="players",
    )
    add_diamond.choice("--kind", ["slow-pitch", "fast-pitch", "youth"], default="slow-pitch")
    add_diamond.required_int("--capacity", "--base-distance-m", "--fence-distance-m")
    add_diamond.choice("--surface", ["grass", "turf", "clay"], default="grass")
    add_diamond.optional_int("--spectator-seats", default=0)
    add_diamond.flag("--floodlit", "--scoreboard", "--backstop")
    add_diamond.optional_int("--dugouts", default=2)
    add_diamond.optional_int(
        "--bat-sets", "--glove-pairs", "--helmet-sets", "--balls-available", default=0
    )
    add_diamond.required_int("--hourly-cents", "--deposit-cents")
    add_diamond.optional_int(
        "--bat-cents", "--glove-cents", "--helmet-cents", "--ball-cents", default=0
    )
    book_diamond.choice(
        "--format",
        ["ten-a-side", "nine-a-side", "batting-practice"],
        default="ten-a-side",
    )
    book_diamond.purpose_choice()
    book_diamond.choice("--division", ["men", "women", "mixed", "junior"], default="mixed")
    book_diamond.level_choice()
    book_diamond.optional("--coach", "--umpire", "--scorekeeper")
    book_diamond.optional_int("--innings", default=7)
    book_diamond.optional_int("--youngest-age", "--wind-knots", default=0)
    book_diamond.choice("--ball-size", ["11-inch", "12-inch"], default="12-inch")
    book_diamond.optional_int("--bats-used", "--gloves-used", "--helmets-used", default=0)
    book_diamond.optional_int("--balls-used", default=1)
    booking_leaves(softball, "softball")
