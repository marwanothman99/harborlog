"""Dodgeball court bookings parser leaves."""

from __future__ import annotations

from moorwise import dodgeball
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_dodgeball_commands(commands: Subparsers) -> None:
    actions, add_court, book_court = sport_leaves(commands, "dodgeball", "court")
    add_court.choice("--kind", dodgeball.COURT_KINDS, default="indoor")
    add_court.choice(
        "--surface",
        dodgeball.SURFACES,
        default="synthetic",
    )
    add_court.optional_int("--ceiling-cm", "--spectator-seats", default=0)
    add_court.flag("--floodlit")
    add_court.optional_int(
        "--balls-available", "--knee-pads", "--bib-sets", "--shoe-pairs", default=0
    )
    add_court.required_int("--hourly-cents", "--deposit-cents")
    add_court.optional_int(
        "--ball-cents", "--knee-pad-cents", "--bib-cents", "--shoe-cents", default=0
    )
    book_court.choice("--format", dodgeball.FORMATS, default="sixes")
    book_court.purpose_choice()
    book_court.choice("--ball-type", dodgeball.BALL_TYPES, default="foam")
    book_court.optional_int("--best-of", default=5)
    book_court.level_choice()
    book_court.optional("--coach", "--referee")
    book_court.optional_int("--youngest-age", "--wind-knots", default=0)
    book_court.optional_int("--balls-used", default=5)
    book_court.optional_int("--knee-pads-used", "--bibs-used", "--shoes-used", default=0)
    booking_leaves(actions, "dodgeball")
