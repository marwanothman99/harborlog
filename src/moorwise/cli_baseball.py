"""Baseball diamond bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import (
    Subparsers,
    booking_leaves,
    choice,
    flag,
    level_choice,
    optional,
    optional_int,
    purpose_choice,
    required_int,
    venue_group,
)


def add_baseball_commands(commands: Subparsers) -> None:
    baseball, add_diamond, book_diamond = venue_group(
        commands,
        "baseball",
        "baseball diamonds",
        unit="diamond",
        label="baseball diamond",
        guests="players",
    )
    choice(add_diamond, "--kind", ["regulation", "intermediate", "youth"], default="regulation")
    required_int(
        add_diamond, "--capacity", "--base-distance-m", "--mound-distance-m", "--fence-distance-m"
    )
    choice(add_diamond, "--surface", ["grass", "turf", "clay"], default="grass")
    optional_int(add_diamond, "--spectator-seats", default=0)
    flag(add_diamond, "--floodlit", "--scoreboard", "--backstop")
    optional_int(add_diamond, "--dugouts", default=2)
    optional_int(add_diamond, "--bullpens", "--batting-cages", default=0)
    optional_int(
        add_diamond,
        "--bat-sets",
        "--glove-pairs",
        "--helmet-sets",
        "--catcher-kits",
        "--pitching-machines",
        "--balls-available",
        default=0,
    )
    required_int(add_diamond, "--hourly-cents", "--deposit-cents")
    optional_int(
        add_diamond,
        "--bat-cents",
        "--glove-cents",
        "--helmet-cents",
        "--catcher-cents",
        "--ball-cents",
        "--machine-cents",
        default=0,
    )
    choice(
        book_diamond,
        "--format",
        ["nine-a-side", "batting-practice", "pitching-practice"],
        default="nine-a-side",
    )
    purpose_choice(book_diamond)
    choice(book_diamond, "--division", ["men", "women", "mixed", "junior"], default="men")
    level_choice(book_diamond)
    optional(book_diamond, "--coach", "--umpire", "--base-umpire")
    optional_int(book_diamond, "--innings", default=9)
    optional_int(book_diamond, "--youngest-age", "--pitch-limit", "--mercy-rule-runs", default=0)
    choice(book_diamond, "--bat-material", ["wood", "composite", "aluminium"], default="wood")
    flag(book_diamond, "--designated-hitter")
    optional_int(book_diamond, "--wind-knots", default=0)
    optional_int(
        book_diamond,
        "--bats-used",
        "--gloves-used",
        "--helmets-used",
        "--catcher-kits-used",
        "--machines-used",
        default=0,
    )
    optional_int(book_diamond, "--balls-used", default=1)
    booking_leaves(baseball, "baseball")
