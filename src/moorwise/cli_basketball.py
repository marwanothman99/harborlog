"""Basketball court bookings parser leaves."""

from __future__ import annotations

from moorwise import basketball
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_basketball_commands(commands: Subparsers) -> None:
    actions, add_court, book_court = sport_leaves(commands, "basketball", "court")
    add_court.choice("--kind", basketball.COURT_KINDS, default="indoor")
    add_court.choice("--court-size", basketball.COURT_SIZES, default="full")
    add_court.choice(
        "--surface",
        basketball.SURFACES,
        default="synthetic",
    )
    add_court.required_int("--capacity", "--length-cm")
    add_court.optional_int("--ceiling-cm", "--spectator-seats", default=0)
    add_court.optional_int("--hoops", default=2)
    add_court.flag("--floodlit", "--scoreboard", "--shot-clock")
    add_court.optional_int("--balls-available", "--bib-sets", "--shoe-pairs", default=0)
    add_court.required_int("--hourly-cents", "--deposit-cents")
    add_court.optional_int("--ball-cents", "--bib-cents", "--shoe-cents", default=0)
    book_court.choice("--format", basketball.FORMATS, default="5v5")
    book_court.purpose_choice()
    book_court.level_choice()
    book_court.optional("--coach", "--referee")
    book_court.optional_int("--youngest-age", "--wind-knots", default=0)
    book_court.choice("--ball-size", basketball.BALL_SIZES, default="men")
    book_court.optional_int("--periods", default=4)
    book_court.optional_int("--period-minutes", default=10)
    book_court.optional_int("--hoops-used", default=2)
    book_court.optional_int("--balls-used", default=1)
    book_court.optional_int("--bibs-used", "--shoes-used", default=0)
    booking_leaves(actions, "basketball")
