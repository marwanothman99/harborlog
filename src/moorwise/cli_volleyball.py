"""Volleyball court bookings parser leaves."""

from __future__ import annotations

from moorwise import volleyball
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_volleyball_commands(commands: Subparsers) -> None:
    actions, add_court, book_court = sport_leaves(commands, "volleyball", "court")
    add_court.choice("--kind", volleyball.COURT_KINDS, default="indoor")
    add_court.choice(
        "--surface",
        volleyball.SURFACES,
        default="synthetic",
    )
    add_court.optional_int("--net-height-cm=243 --ceiling-cm --spectator-seats")
    add_court.flag("--floodlit")
    add_court.optional_int("--balls-available --knee-pads --shoe-pairs")
    add_court.required_int("--hourly-cents --deposit-cents")
    add_court.optional_int("--ball-cents --knee-pad-cents --shoe-cents")
    book_court.choice("--format", volleyball.FORMATS, default="sixes")
    book_court.purpose_choice()
    book_court.choice("--scoring", volleyball.SCORING, default="rally-25")
    book_court.optional_int("--best-of", default=3)
    book_court.choice("--division", volleyball.DIVISIONS, default="men")
    book_court.level_choice()
    book_court.optional("--coach")
    book_court.optional_int(
        "--youngest-age --wind-knots --balls-used=1 --knee-pads-used --shoes-used"
    )
    booking_leaves(actions, "volleyball")
