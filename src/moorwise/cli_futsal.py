"""Futsal court bookings parser leaves."""

from __future__ import annotations

from moorwise import futsal
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_futsal_commands(commands: Subparsers) -> None:
    actions, add_court, book_court = sport_leaves(commands, "futsal", "court")
    add_court.choice("--kind", futsal.COURT_KINDS, default="indoor")
    add_court.choice(
        "--court-size",
        futsal.COURT_SIZES,
        default="standard",
    )
    add_court.choice(
        "--surface",
        futsal.SURFACES,
        default="synthetic",
    )
    add_court.required_int("--capacity", "--length-cm", "--width-cm")
    add_court.optional_int("--ceiling-cm", "--spectator-seats", default=0)
    add_court.optional_int("--goals", default=2)
    add_court.flag("--floodlit", "--scoreboard", "--foul-board")
    add_court.optional_int(
        "--balls-available", "--bib-sets", "--shoe-pairs", "--glove-pairs", default=0
    )
    add_court.required_int("--hourly-cents", "--deposit-cents")
    add_court.optional_int(
        "--ball-cents", "--bib-cents", "--shoe-cents", "--glove-cents", default=0
    )
    book_court.choice("--format", futsal.FORMATS, default="5v5")
    book_court.purpose_choice()
    book_court.choice("--division", futsal.DIVISIONS, default="mixed")
    book_court.level_choice()
    book_court.optional("--coach", "--referee", "--second-referee")
    book_court.optional_int("--youngest-age", "--wind-knots", default=0)
    book_court.choice("--ball-size", futsal.BALL_SIZES, default="standard")
    book_court.optional_int("--halves", default=2)
    book_court.optional_int("--half-minutes", default=20)
    book_court.optional_int("--goals-used", default=2)
    book_court.optional_int("--foul-limit", default=5)
    book_court.optional_int("--extra-time-minutes", default=0)
    book_court.optional_int("--balls-used", default=1)
    book_court.optional_int("--bibs-used", "--shoes-used", "--gloves-used", default=0)
    booking_leaves(actions, "futsal")
