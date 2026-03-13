"""Roller hockey rink bookings parser leaves."""

from __future__ import annotations

from moorwise import roller_hockey
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_roller_hockey_commands(commands: Subparsers) -> None:
    actions, add_rink, book_rink = sport_leaves(commands, "roller-hockey", "rink")
    add_rink.choice("--kind", roller_hockey.RINK_KINDS, default="indoor")
    add_rink.choice("--rink-size", roller_hockey.RINK_SIZES, default="championship")
    add_rink.choice(
        "--surface",
        roller_hockey.SURFACES,
        default="sport-court",
    )
    add_rink.required_int("--capacity", "--length-cm", "--width-cm")
    add_rink.optional_int("--ceiling-cm", "--spectator-seats", "--changing-rooms", default=0)
    add_rink.optional_int("--goals", default=2)
    add_rink.flag("--floodlit", "--scoreboard", "--goal-nets", "--boards", "--penalty-box")
    add_rink.optional_int(
        "--pucks-available",
        "--stick-sets",
        "--skate-pairs",
        "--helmet-sets",
        "--glove-sets",
        "--shin-guard-sets",
        "--keeper-kits",
        default=0,
    )
    add_rink.required_int("--hourly-cents", "--deposit-cents")
    add_rink.optional_int(
        "--puck-cents",
        "--stick-cents",
        "--skate-cents",
        "--helmet-cents",
        "--glove-cents",
        "--shin-guard-cents",
        "--keeper-kit-cents",
        default=0,
    )
    book_rink.choice(
        "--format",
        roller_hockey.FORMATS,
        default="four-a-side",
    )
    book_rink.purpose_choice()
    book_rink.choice("--division", roller_hockey.DIVISIONS, default="men")
    book_rink.level_choice()
    book_rink.optional("--coach", "--referee", "--linesman")
    book_rink.optional_int("--youngest-age", "--extra-time-minutes", "--wind-knots", default=0)
    book_rink.optional_int("--periods", default=3)
    book_rink.optional_int("--period-minutes", default=20)
    book_rink.flag("--body-checking", "--penalty-shootout")
    book_rink.optional_int("--goals-used", default=2)
    book_rink.optional_int("--pucks-used", default=1)
    book_rink.optional_int(
        "--sticks-used",
        "--skates-used",
        "--helmets-used",
        "--gloves-used",
        "--shin-guards-used",
        "--keeper-kits-used",
        default=0,
    )
    booking_leaves(actions, "roller-hockey")
