"""Ice hockey rink bookings parser leaves."""

from __future__ import annotations

from moorwise import ice_hockey
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_ice_hockey_commands(commands: Subparsers) -> None:
    actions, add_rink, book_rink = sport_leaves(commands, "ice-hockey", "rink")
    add_rink.choice("--kind", ice_hockey.RINK_KINDS, default="indoor")
    add_rink.choice("--rink-size", ice_hockey.RINK_SIZES, default="championship")
    add_rink.choice("--surface", ice_hockey.SURFACES, default="artificial-ice")
    add_rink.required_int("--capacity", "--length-cm", "--width-cm")
    add_rink.optional_int(
        "--ceiling-cm", "--spectator-seats", "--changing-rooms", "--penalty-boxes", default=0
    )
    add_rink.optional_int("--goals", default=2)
    add_rink.flag(
        "--floodlit", "--scoreboard", "--goal-nets", "--boards", "--glass", "--resurfacer"
    )
    add_rink.optional_int(
        "--pucks-available",
        "--stick-sets",
        "--helmet-sets",
        "--glove-sets",
        "--skate-pairs",
        "--pad-sets",
        "--keeper-kits",
        default=0,
    )
    add_rink.required_int("--hourly-cents", "--deposit-cents")
    add_rink.optional_int(
        "--puck-cents",
        "--stick-cents",
        "--helmet-cents",
        "--glove-cents",
        "--skate-cents",
        "--pad-cents",
        "--keeper-kit-cents",
        default=0,
    )
    book_rink.choice("--format", ice_hockey.FORMATS, default="six-a-side")
    book_rink.purpose_choice()
    book_rink.choice("--division", ice_hockey.DIVISIONS, default="men")
    book_rink.level_choice()
    book_rink.optional("--coach", "--referee", "--linesman")
    book_rink.optional_int("--youngest-age", "--overtime-minutes", "--wind-knots", default=0)
    book_rink.flag("--penalty-shootout", "--body-checking", "--ice-resurfaced")
    book_rink.optional_int("--periods", default=3)
    book_rink.optional_int("--period-minutes", default=20)
    book_rink.optional_int("--goals-used", default=2)
    book_rink.optional_int("--pucks-used", default=1)
    book_rink.optional_int(
        "--sticks-used",
        "--helmets-used",
        "--gloves-used",
        "--skates-used",
        "--pads-used",
        "--keeper-kits-used",
        default=0,
    )
    booking_leaves(actions, "ice-hockey")
