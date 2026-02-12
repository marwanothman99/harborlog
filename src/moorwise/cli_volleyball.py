"""Volleyball court bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import Subparsers, booking_leaves, venue_leaves


def add_volleyball_commands(commands: Subparsers) -> None:
    volleyball, add_court, book_court = venue_leaves(
        commands,
        "volleyball",
        "volleyball courts",
        unit="court",
        label="volleyball court",
        guests="players",
    )
    add_court.choice("--kind", ["indoor", "beach", "outdoor"], default="indoor")
    add_court.choice(
        "--surface",
        ["sprung-wood", "synthetic", "sand", "acrylic"],
        default="synthetic",
    )
    add_court.optional_int("--net-height-cm", default=243)
    add_court.optional_int("--ceiling-cm", "--spectator-seats", default=0)
    add_court.flag("--floodlit")
    add_court.optional_int("--balls-available", "--knee-pads", "--shoe-pairs", default=0)
    add_court.required_int("--hourly-cents", "--deposit-cents")
    add_court.optional_int("--ball-cents", "--knee-pad-cents", "--shoe-cents", default=0)
    book_court.choice("--format", ["pairs", "triples", "fours", "sixes"], default="sixes")
    book_court.purpose_choice()
    book_court.choice("--scoring", ["rally-25", "rally-21", "rally-15"], default="rally-25")
    book_court.optional_int("--best-of", default=3)
    book_court.choice("--division", ["men", "women", "mixed", "junior"], default="men")
    book_court.level_choice()
    book_court.optional("--coach")
    book_court.optional_int("--youngest-age", "--wind-knots", default=0)
    book_court.optional_int("--balls-used", default=1)
    book_court.optional_int("--knee-pads-used", "--shoes-used", default=0)
    booking_leaves(volleyball, "volleyball")
