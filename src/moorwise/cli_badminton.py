"""Badminton court bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import Subparsers, booking_leaves, venue_leaves


def add_badminton_commands(commands: Subparsers) -> None:
    badminton, add_court, book_court = venue_leaves(
        commands,
        "badminton",
        "badminton courts",
        unit="court",
        label="badminton court",
        guests="players",
    )
    add_court.choice("--kind", ["indoor", "outdoor"], default="indoor")
    add_court.choice("--surface", ["sprung-wood", "synthetic", "acrylic"], default="synthetic")
    add_court.optional_int("--ceiling-cm", "--spectator-seats", default=0)
    add_court.flag("--air-conditioned")
    add_court.optional_int("--racket-sets", "--shoe-pairs", "--shuttles-available", default=0)
    add_court.required_int("--hourly-cents", "--deposit-cents")
    add_court.optional_int("--racket-cents", "--shuttle-cents", "--shoe-cents", default=0)
    book_court.choice("--format", ["singles", "doubles", "mixed-doubles"], default="singles")
    book_court.choice("--purpose", ["match", "practice", "coaching"], default="match")
    book_court.choice("--scoring", ["rally-21", "rally-15"], default="rally-21")
    book_court.optional_int("--best-of", default=3)
    book_court.optional("--coach")
    book_court.choice("--shuttle-type", ["feather", "nylon"], default="nylon")
    book_court.optional_int("--wind-knots", "--rackets-used", "--shoes-used", default=0)
    book_court.optional_int("--shuttles-used", default=1)
    booking_leaves(badminton, "badminton")
