"""Floorball rink bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_floorball_commands(commands: Subparsers) -> None:
    floorball, add_rink, book_rink = sport_leaves(commands, "floorball", "rink")
    add_rink.choice("--kind", ["full", "small", "training"], default="full")
    add_rink.choice("--surface", ["synthetic", "parquet", "sport-court"], default="synthetic")
    add_rink.required_int("--capacity", "--length-cm", "--width-cm")
    add_rink.optional_int("--ceiling-cm", default=800)
    add_rink.optional_int("--goals", default=2)
    add_rink.optional_int("--board-height-cm", default=50)
    add_rink.optional_int("--spectator-seats", default=0)
    add_rink.flag("--scoreboard", "--penalty-benches")
    add_rink.optional_int(
        "--balls-available",
        "--stick-sets",
        "--bib-sets",
        "--keeper-kits",
        "--eyewear-sets",
        default=0,
    )
    add_rink.required_int("--hourly-cents", "--deposit-cents")
    add_rink.optional_int(
        "--ball-cents",
        "--stick-cents",
        "--bib-cents",
        "--keeper-kit-cents",
        "--eyewear-cents",
        default=0,
    )
    book_rink.choice(
        "--format", ["six-a-side", "three-a-side", "skills-practice"], default="six-a-side"
    )
    book_rink.purpose_choice()
    book_rink.choice("--division", ["men", "women", "mixed", "junior", "masters"], default="mixed")
    book_rink.level_choice()
    book_rink.optional("--coach", "--referee", "--second-referee")
    book_rink.optional_int("--youngest-age", "--extra-time-minutes", default=0)
    book_rink.choice("--ball-type", ["standard", "soft"], default="standard")
    book_rink.optional_int("--periods", default=3)
    book_rink.optional_int("--period-minutes", default=20)
    book_rink.flag("--penalty-shootout")
    book_rink.optional_int("--goals-used", default=2)
    book_rink.optional_int("--balls-used", default=1)
    book_rink.optional_int(
        "--sticks-used", "--bibs-used", "--keeper-kits-used", "--eyewear-used", default=0
    )
    booking_leaves(floorball, "floorball")
