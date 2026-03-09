"""Korfball court bookings parser leaves."""

from __future__ import annotations

from moorwise import korfball
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_korfball_commands(commands: Subparsers) -> None:
    actions, add_court, book_court = sport_leaves(commands, "korfball", "court")
    add_court.choice("--kind", korfball.COURT_KINDS, default="indoor")
    add_court.choice("--court-size", korfball.COURT_SIZES, default="full")
    add_court.choice(
        "--surface",
        korfball.SURFACES,
        default="synthetic",
    )
    add_court.required_int("--capacity", "--length-cm", "--width-cm")
    add_court.optional_int("--ceiling-cm", "--spectator-seats", default=0)
    add_court.optional_int("--korfs", default=2)
    add_court.optional_int("--korf-height-cm", default=350)
    add_court.flag("--floodlit", "--scoreboard", "--shot-clock", "--post-padding")
    add_court.optional_int("--balls-available", "--bib-sets", "--shoe-pairs", default=0)
    add_court.required_int("--hourly-cents", "--deposit-cents")
    add_court.optional_int("--ball-cents", "--bib-cents", "--shoe-cents", default=0)
    book_court.choice(
        "--format",
        korfball.FORMATS,
        default="eight-a-side",
    )
    book_court.purpose_choice()
    book_court.choice("--division", korfball.DIVISIONS, default="mixed")
    book_court.level_choice()
    book_court.optional("--coach", "--referee", "--second-referee")
    book_court.optional_int("--youngest-age", "--wind-knots", "--extra-time-minutes", default=0)
    book_court.choice("--ball-size", korfball.BALL_SIZES, default="size-5")
    book_court.optional_int("--halves", default=2)
    book_court.optional_int("--half-minutes", default=25)
    book_court.optional_int("--korfs-used", default=2)
    book_court.optional_int("--shot-clock-seconds", default=0)
    book_court.optional_int("--balls-used", default=1)
    book_court.optional_int("--bibs-used", "--shoes-used", default=0)
    booking_leaves(actions, "korfball")
