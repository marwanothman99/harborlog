"""Rink hockey rink bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_rink_hockey_commands(commands: Subparsers) -> None:
    rink_hockey, add_rink, book_rink = sport_leaves(commands, "rink-hockey", "rink")
    add_rink.choice("--kind", ["indoor", "outdoor"], default="indoor")
    add_rink.choice("--rink-size", ["championship", "standard", "training"], default="championship")
    add_rink.choice(
        "--surface",
        ["parquet", "sport-court", "polished-concrete", "asphalt"],
        default="parquet",
    )
    add_rink.required_int("--capacity", "--length-cm", "--width-cm")
    add_rink.optional_int("--ceiling-cm", "--spectator-seats", "--changing-rooms", default=0)
    add_rink.optional_int("--goals", default=2)
    add_rink.flag("--floodlit", "--scoreboard", "--goal-nets", "--boards", "--penalty-box")
    add_rink.optional_int(
        "--balls-available",
        "--stick-sets",
        "--skate-pairs",
        "--helmet-sets",
        "--glove-sets",
        "--keeper-kits",
        default=0,
    )
    add_rink.required_int("--hourly-cents", "--deposit-cents")
    add_rink.optional_int(
        "--ball-cents",
        "--stick-cents",
        "--skate-cents",
        "--helmet-cents",
        "--glove-cents",
        "--keeper-kit-cents",
        default=0,
    )
    book_rink.choice(
        "--format",
        ["five-a-side", "four-a-side", "three-a-side", "goalkeeper-practice"],
        default="five-a-side",
    )
    book_rink.purpose_choice()
    book_rink.choice("--division", ["men", "women", "mixed", "junior", "masters"], default="men")
    book_rink.level_choice()
    book_rink.optional("--coach", "--referee", "--second-referee")
    book_rink.optional_int("--youngest-age", "--extra-time-minutes", "--wind-knots", default=0)
    book_rink.optional_int("--halves", default=2)
    book_rink.optional_int("--half-minutes", default=25)
    book_rink.flag("--penalty-shootout")
    book_rink.optional_int("--goals-used", default=2)
    book_rink.optional_int("--balls-used", default=1)
    book_rink.optional_int(
        "--sticks-used",
        "--skates-used",
        "--helmets-used",
        "--gloves-used",
        "--keeper-kits-used",
        default=0,
    )
    booking_leaves(rink_hockey, "rink-hockey")
