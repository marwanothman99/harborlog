"""Futsal court bookings parser leaves."""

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


def add_futsal_commands(commands: Subparsers) -> None:
    futsal, add_court, book_court = venue_group(
        commands,
        "futsal",
        "futsal courts",
        unit="court",
        label="futsal court",
        guests="players",
    )
    choice(add_court, "--kind", ["indoor", "outdoor"], default="indoor")
    choice(
        add_court,
        "--court-size",
        ["international", "standard", "training"],
        default="standard",
    )
    choice(
        add_court,
        "--surface",
        ["wood", "synthetic", "asphalt", "concrete"],
        default="synthetic",
    )
    required_int(add_court, "--capacity", "--length-cm", "--width-cm")
    optional_int(add_court, "--ceiling-cm", "--spectator-seats", default=0)
    optional_int(add_court, "--goals", default=2)
    flag(add_court, "--floodlit", "--scoreboard", "--foul-board")
    optional_int(
        add_court, "--balls-available", "--bib-sets", "--shoe-pairs", "--glove-pairs", default=0
    )
    required_int(add_court, "--hourly-cents", "--deposit-cents")
    optional_int(
        add_court, "--ball-cents", "--bib-cents", "--shoe-cents", "--glove-cents", default=0
    )
    choice(book_court, "--format", ["5v5", "4v4", "3v3", "shooting"], default="5v5")
    choice(
        book_court,
        "--purpose",
        ["match", "practice", "coaching", "tournament"],
        default="match",
    )
    choice(book_court, "--division", ["men", "women", "mixed", "junior"], default="mixed")
    level_choice(book_court)
    optional(book_court, "--coach", "--referee", "--second-referee")
    optional_int(book_court, "--youngest-age", "--wind-knots", default=0)
    choice(book_court, "--ball-size", ["junior", "standard"], default="standard")
    optional_int(book_court, "--halves", default=2)
    optional_int(book_court, "--half-minutes", default=20)
    optional_int(book_court, "--goals-used", default=2)
    optional_int(book_court, "--foul-limit", default=5)
    optional_int(book_court, "--extra-time-minutes", default=0)
    optional_int(book_court, "--balls-used", default=1)
    optional_int(book_court, "--bibs-used", "--shoes-used", "--gloves-used", default=0)
    booking_leaves(futsal, "futsal")
