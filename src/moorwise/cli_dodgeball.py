"""Dodgeball court bookings parser leaves."""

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


def add_dodgeball_commands(commands: Subparsers) -> None:
    dodgeball, add_court, book_court = venue_group(
        commands,
        "dodgeball",
        "dodgeball courts",
        unit="court",
        label="dodgeball court",
        guests="players",
    )
    choice(add_court, "--kind", ["indoor", "outdoor"], default="indoor")
    choice(
        add_court,
        "--surface",
        ["sprung-wood", "synthetic", "acrylic", "asphalt"],
        default="synthetic",
    )
    optional_int(add_court, "--ceiling-cm", "--spectator-seats", default=0)
    flag(add_court, "--floodlit")
    optional_int(
        add_court, "--balls-available", "--knee-pads", "--bib-sets", "--shoe-pairs", default=0
    )
    required_int(add_court, "--hourly-cents", "--deposit-cents")
    optional_int(
        add_court, "--ball-cents", "--knee-pad-cents", "--bib-cents", "--shoe-cents", default=0
    )
    choice(book_court, "--format", ["trios", "quartets", "sixes", "eights"], default="sixes")
    choice(
        book_court,
        "--purpose",
        ["match", "practice", "coaching", "tournament"],
        default="match",
    )
    choice(book_court, "--ball-type", ["foam", "cloth", "rubber"], default="foam")
    optional_int(book_court, "--best-of", default=5)
    level_choice(book_court)
    optional(book_court, "--coach")
    optional(book_court, "--referee")
    optional_int(book_court, "--youngest-age", "--wind-knots", default=0)
    optional_int(book_court, "--balls-used", default=5)
    optional_int(book_court, "--knee-pads-used", "--bibs-used", "--shoes-used", default=0)
    booking_leaves(dodgeball, "dodgeball")
