"""Squash court bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import Subparsers, booking_leaves, venue_leaves


def add_squash_commands(commands: Subparsers) -> None:
    squash, add_court, book_court = venue_leaves(
        commands,
        "squash",
        "squash courts",
        unit="court",
        label="squash court",
        guests="players",
    )
    add_court.choice("--kind", ["singles", "doubles"], default="singles")
    add_court.required_int("--width-cm")
    add_court.choice("--back-wall", ["glass", "plaster"], default="plaster")
    add_court.choice("--floor", ["maple", "synthetic"], default="maple")
    add_court.optional_int("--spectator-seats", default=0)
    add_court.flag("--air-conditioned")
    add_court.optional_int("--racket-sets", "--eyewear-sets", "--balls-available", default=0)
    add_court.required_int("--hourly-cents", "--deposit-cents")
    add_court.optional_int("--racket-cents", "--ball-cents", "--eyewear-cents", default=0)
    book_court.choice("--format", ["singles", "doubles"], default="singles")
    book_court.choice("--purpose", ["match", "practice", "coaching"], default="match")
    book_court.choice("--scoring", ["par-11", "english-9"], default="par-11")
    book_court.optional_int("--best-of", default=5)
    book_court.optional("--coach")
    book_court.optional_int("--youngest-age", "--rackets-used", "--eyewear-used", default=0)
    book_court.optional_int("--balls-used", default=1)
    booking_leaves(squash, "squash")
