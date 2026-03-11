"""Ringette rink bookings parser leaves."""

from __future__ import annotations

from moorwise import ringette
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_ringette_commands(commands: Subparsers) -> None:
    actions, add_rink, book_rink = sport_leaves(commands, "ringette", "rink")
    add_rink.choice("--kind", ringette.RINK_KINDS, default="indoor")
    add_rink.choice("--rink-size", ringette.RINK_SIZES, default="championship")
    add_rink.choice("--surface", ringette.SURFACES, default="artificial-ice")
    add_rink.required_int("--capacity", "--length-cm", "--width-cm")
    add_rink.optional_int("--ceiling-cm", default=0)
    add_rink.optional_int("--goals", default=2)
    add_rink.optional_int("--spectator-seats", "--changing-rooms", "--penalty-boxes", default=0)
    add_rink.flag(
        "--floodlit",
        "--scoreboard",
        "--shot-clock",
        "--goal-nets",
        "--boards",
        "--free-play-lines",
        "--resurfacer",
    )
    add_rink.optional_int(
        "--rings-available",
        "--stick-sets",
        "--skate-pairs",
        "--helmet-sets",
        "--glove-sets",
        "--bib-sets",
        "--keeper-kits",
        default=0,
    )
    add_rink.required_int("--hourly-cents", "--deposit-cents")
    add_rink.optional_int(
        "--ring-cents",
        "--stick-cents",
        "--skate-cents",
        "--helmet-cents",
        "--glove-cents",
        "--bib-cents",
        "--keeper-kit-cents",
        default=0,
    )
    book_rink.choice("--format", ringette.FORMATS, default="six-a-side")
    book_rink.purpose_choice()
    book_rink.choice("--division", ringette.DIVISIONS, default="women")
    book_rink.level_choice()
    book_rink.optional("--coach", "--referee", "--second-referee")
    book_rink.optional_int("--youngest-age", "--extra-time-minutes", "--wind-knots", default=0)
    book_rink.optional_int("--halves", default=2)
    book_rink.optional_int("--half-minutes", default=20)
    book_rink.flag("--penalty-shootout", "--sin-bin", "--ice-resurfaced")
    book_rink.optional_int("--shot-clock-seconds", default=30)
    book_rink.flag("--free-play-lines")
    book_rink.optional_int("--goals-used", default=2)
    book_rink.optional_int("--rings-used", default=1)
    book_rink.optional_int(
        "--sticks-used",
        "--skates-used",
        "--helmets-used",
        "--gloves-used",
        "--bibs-used",
        "--keeper-kits-used",
        default=0,
    )
    booking_leaves(actions, "ringette")
