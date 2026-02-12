"""Dodgeball court bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import Subparsers, booking_leaves, venue_leaves


def add_dodgeball_commands(commands: Subparsers) -> None:
    dodgeball, add_court, book_court = venue_leaves(
        commands,
        "dodgeball",
        "dodgeball courts",
        unit="court",
        label="dodgeball court",
        guests="players",
    )
    add_court.choice("--kind", ["indoor", "outdoor"], default="indoor")
    add_court.choice(
        "--surface",
        ["sprung-wood", "synthetic", "acrylic", "asphalt"],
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
    book_court.choice("--format", ["trios", "quartets", "sixes", "eights"], default="sixes")
    book_court.purpose_choice()
    book_court.choice("--ball-type", ["foam", "cloth", "rubber"], default="foam")
    book_court.optional_int("--best-of", default=5)
    book_court.level_choice()
    book_court.optional("--coach", "--referee")
    book_court.optional_int("--youngest-age", "--wind-knots", default=0)
    book_court.optional_int("--balls-used", default=5)
    book_court.optional_int("--knee-pads-used", "--bibs-used", "--shoes-used", default=0)
    booking_leaves(dodgeball, "dodgeball")
