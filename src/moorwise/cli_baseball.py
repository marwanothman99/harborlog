"""Baseball diamond bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import Subparsers, booking_leaves, venue_leaves


def add_baseball_commands(commands: Subparsers) -> None:
    baseball, add_diamond, book_diamond = venue_leaves(
        commands,
        "baseball",
        "baseball diamonds",
        unit="diamond",
        label="baseball diamond",
        guests="players",
    )
    add_diamond.choice("--kind", ["regulation", "intermediate", "youth"], default="regulation")
    add_diamond.required_int(
        "--capacity", "--base-distance-m", "--mound-distance-m", "--fence-distance-m"
    )
    add_diamond.choice("--surface", ["grass", "turf", "clay"], default="grass")
    add_diamond.optional_int("--spectator-seats", default=0)
    add_diamond.flag("--floodlit", "--scoreboard", "--backstop")
    add_diamond.optional_int("--dugouts", default=2)
    add_diamond.optional_int("--bullpens", "--batting-cages", default=0)
    add_diamond.optional_int(
        "--bat-sets",
        "--glove-pairs",
        "--helmet-sets",
        "--catcher-kits",
        "--pitching-machines",
        "--balls-available",
        default=0,
    )
    add_diamond.required_int("--hourly-cents", "--deposit-cents")
    add_diamond.optional_int(
        "--bat-cents",
        "--glove-cents",
        "--helmet-cents",
        "--catcher-cents",
        "--ball-cents",
        "--machine-cents",
        default=0,
    )
    book_diamond.choice(
        "--format",
        ["nine-a-side", "batting-practice", "pitching-practice"],
        default="nine-a-side",
    )
    book_diamond.purpose_choice()
    book_diamond.choice("--division", ["men", "women", "mixed", "junior"], default="men")
    book_diamond.level_choice()
    book_diamond.optional("--coach", "--umpire", "--base-umpire")
    book_diamond.optional_int("--innings", default=9)
    book_diamond.optional_int("--youngest-age", "--pitch-limit", "--mercy-rule-runs", default=0)
    book_diamond.choice("--bat-material", ["wood", "composite", "aluminium"], default="wood")
    book_diamond.flag("--designated-hitter")
    book_diamond.optional_int("--wind-knots", default=0)
    book_diamond.optional_int(
        "--bats-used",
        "--gloves-used",
        "--helmets-used",
        "--catcher-kits-used",
        "--machines-used",
        default=0,
    )
    book_diamond.optional_int("--balls-used", default=1)
    booking_leaves(baseball, "baseball")
