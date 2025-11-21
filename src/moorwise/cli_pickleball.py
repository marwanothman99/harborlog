"""Pickleball court bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import (
    Subparsers,
    booking_leaves,
    choice,
    flag,
    level_choice,
    optional,
    optional_int,
    required_int,
    venue_group,
)


def add_pickleball_commands(commands: Subparsers) -> None:
    pickleball, add_court, book_court = venue_group(
        commands,
        "pickleball",
        "pickleball courts",
        unit="court",
        label="pickleball court",
        guests="players",
    )
    choice(add_court, "--kind", ["indoor", "outdoor"], default="indoor")
    choice(add_court, "--surface", ["synthetic", "acrylic", "concrete"], default="acrylic")
    optional_int(add_court, "--ceiling-cm", "--spectator-seats", default=0)
    flag(add_court, "--floodlit")
    choice(add_court, "--net-type", ["portable", "permanent"], default="portable")
    optional_int(add_court, "--paddle-sets", "--shoe-pairs", "--balls-available", default=0)
    required_int(add_court, "--hourly-cents", "--deposit-cents")
    optional_int(add_court, "--paddle-cents", "--ball-cents", "--shoe-cents", default=0)
    choice(book_court, "--format", ["singles", "doubles", "mixed-doubles"], default="doubles")
    choice(
        book_court,
        "--purpose",
        ["match", "practice", "coaching", "tournament"],
        default="match",
    )
    choice(book_court, "--scoring", ["rally-11", "rally-15", "rally-21"], default="rally-11")
    optional_int(book_court, "--best-of", default=3)
    level_choice(book_court)
    optional(book_court, "--coach", "--referee")
    optional_int(book_court, "--youngest-age", "--wind-knots", default=0)
    choice(book_court, "--ball-type", ["indoor", "outdoor"], default="indoor")
    optional_int(book_court, "--paddles-used", "--shoes-used", default=0)
    optional_int(book_court, "--balls-used", default=1)
    booking_leaves(pickleball, "pickleball")
