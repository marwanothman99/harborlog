"""Pickleball court bookings parser leaves."""

from __future__ import annotations

from moorwise import pickleball
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_pickleball_commands(commands: Subparsers) -> None:
    actions, add_court, book_court = sport_leaves(commands, "pickleball", "court")
    add_court.choice("--kind", pickleball.COURT_KINDS, default="indoor")
    add_court.choice("--surface", pickleball.SURFACES, default="acrylic")
    add_court.optional_int("--ceiling-cm", "--spectator-seats", default=0)
    add_court.flag("--floodlit")
    add_court.choice("--net-type", pickleball.NET_TYPES, default="portable")
    add_court.optional_int("--paddle-sets", "--shoe-pairs", "--balls-available", default=0)
    add_court.required_int("--hourly-cents", "--deposit-cents")
    add_court.optional_int("--paddle-cents", "--ball-cents", "--shoe-cents", default=0)
    book_court.choice("--format", pickleball.FORMATS, default="doubles")
    book_court.purpose_choice()
    book_court.choice("--scoring", pickleball.SCORING, default="rally-11")
    book_court.optional_int("--best-of", default=3)
    book_court.level_choice()
    book_court.optional("--coach", "--referee")
    book_court.optional_int("--youngest-age", "--wind-knots", default=0)
    book_court.choice("--ball-type", pickleball.COURT_KINDS, default="indoor")
    book_court.optional_int("--paddles-used", "--shoes-used", default=0)
    book_court.optional_int("--balls-used", default=1)
    booking_leaves(actions, "pickleball")
