"""Broomball rink bookings parser leaves."""

from __future__ import annotations

from moorwise import broomball
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_broomball_commands(commands: Subparsers) -> None:
    actions, add_rink, book_rink = sport_leaves(commands, "broomball", "rink")
    add_rink.choice("--kind", broomball.RINK_KINDS, default="indoor")
    add_rink.choice("--rink-size", broomball.RINK_SIZES, default="full")
    add_rink.choice("--surface", broomball.SURFACES, default="artificial-ice")
    add_rink.required_int("--capacity", "--length-cm", "--width-cm")
    add_rink.optional_int("--ceiling-cm", default=0)
    add_rink.optional_int("--goals", default=2)
    add_rink.optional_int("--spectator-seats", "--changing-rooms", default=0)
    add_rink.flag(
        "--floodlit", "--scoreboard", "--goal-nets", "--boards", "--penalty-box", "--resurfacer"
    )
    add_rink.optional_int(
        "--balls-available",
        "--broom-sets",
        "--shoe-pairs",
        "--helmet-sets",
        "--bib-sets",
        "--keeper-kits",
        default=0,
    )
    add_rink.required_int("--hourly-cents", "--deposit-cents")
    add_rink.optional_int(
        "--ball-cents",
        "--broom-cents",
        "--shoe-cents",
        "--helmet-cents",
        "--bib-cents",
        "--keeper-kit-cents",
        default=0,
    )
    book_rink.choice("--format", broomball.FORMATS, default="six-a-side")
    book_rink.purpose_choice()
    book_rink.choice("--division", broomball.DIVISIONS, default="mixed")
    book_rink.level_choice()
    book_rink.optional("--coach", "--referee", "--second-referee")
    book_rink.optional_int("--youngest-age", "--extra-time-minutes", "--wind-knots", default=0)
    book_rink.optional_int("--halves", default=2)
    book_rink.optional_int("--half-minutes", default=18)
    book_rink.flag("--penalty-shootout", "--ice-resurfaced")
    book_rink.optional_int("--goals-used", default=2)
    book_rink.optional_int("--balls-used", default=1)
    book_rink.optional_int(
        "--brooms-used",
        "--shoes-used",
        "--helmets-used",
        "--bibs-used",
        "--keeper-kits-used",
        default=0,
    )
    booking_leaves(actions, "broomball")
