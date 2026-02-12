"""Pickleball court bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import Subparsers, booking_leaves, venue_leaves


def add_pickleball_commands(commands: Subparsers) -> None:
    pickleball, add_court, book_court = venue_leaves(
        commands,
        "pickleball",
        "pickleball courts",
        unit="court",
        label="pickleball court",
        guests="players",
    )
    add_court.choice("--kind", ["indoor", "outdoor"], default="indoor")
    add_court.choice("--surface", ["synthetic", "acrylic", "concrete"], default="acrylic")
    add_court.optional_int("--ceiling-cm", "--spectator-seats", default=0)
    add_court.flag("--floodlit")
    add_court.choice("--net-type", ["portable", "permanent"], default="portable")
    add_court.optional_int("--paddle-sets", "--shoe-pairs", "--balls-available", default=0)
    add_court.required_int("--hourly-cents", "--deposit-cents")
    add_court.optional_int("--paddle-cents", "--ball-cents", "--shoe-cents", default=0)
    book_court.choice("--format", ["singles", "doubles", "mixed-doubles"], default="doubles")
    book_court.purpose_choice()
    book_court.choice("--scoring", ["rally-11", "rally-15", "rally-21"], default="rally-11")
    book_court.optional_int("--best-of", default=3)
    book_court.level_choice()
    book_court.optional("--coach", "--referee")
    book_court.optional_int("--youngest-age", "--wind-knots", default=0)
    book_court.choice("--ball-type", ["indoor", "outdoor"], default="indoor")
    book_court.optional_int("--paddles-used", "--shoes-used", default=0)
    book_court.optional_int("--balls-used", default=1)
    booking_leaves(pickleball, "pickleball")
