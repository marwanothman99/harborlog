"""Squash court bookings parser leaves."""

from __future__ import annotations

from moorwise import squash
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_squash_commands(commands: Subparsers) -> None:
    actions, add_court, book_court = sport_leaves(commands, "squash", "court")
    add_court.choice("--kind", squash.COURT_KINDS, default="singles")
    add_court.required_int("--width-cm")
    add_court.choice("--back-wall", squash.BACK_WALLS, default="plaster")
    add_court.choice("--floor", squash.FLOORS, default="maple")
    add_court.optional_int("--spectator-seats")
    add_court.flag("--air-conditioned")
    add_court.optional_int("--racket-sets --eyewear-sets --balls-available")
    add_court.required_int("--hourly-cents --deposit-cents")
    add_court.optional_int("--racket-cents --ball-cents --eyewear-cents")
    book_court.choice("--format", squash.COURT_KINDS, default="singles")
    book_court.choice("--purpose", squash.PURPOSES, default="match")
    book_court.choice("--scoring", squash.SCORING, default="par-11")
    book_court.optional_int("--best-of", default=5)
    book_court.optional("--coach")
    book_court.optional_int("--youngest-age --rackets-used --eyewear-used --balls-used=1")
    booking_leaves(actions, "squash")
