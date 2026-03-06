"""Tchoukball court bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_tchoukball_commands(commands: Subparsers) -> None:
    tchoukball, add_court, book_court = sport_leaves(commands, "tchoukball", "court")
    add_court.choice("--kind", ["indoor", "outdoor", "beach"], default="indoor")
    add_court.choice("--court-size", ["full", "reduced"], default="full")
    add_court.choice(
        "--surface",
        ["maple", "synthetic", "artificial-grass", "acrylic", "sand"],
        default="synthetic",
    )
    add_court.required_int("--capacity", "--length-cm", "--width-cm")
    add_court.optional_int("--ceiling-cm", "--spectator-seats", default=0)
    add_court.optional_int("--rebound-frames", default=2)
    add_court.optional_int("--forbidden-zone-cm", default=300)
    add_court.flag("--floodlit", "--scoreboard", "--landing-mats")
    add_court.optional_int(
        "--balls-available", "--bib-sets", "--knee-pads", "--shoe-pairs", default=0
    )
    add_court.required_int("--hourly-cents", "--deposit-cents")
    add_court.optional_int(
        "--ball-cents", "--bib-cents", "--knee-pad-cents", "--shoe-cents", default=0
    )
    book_court.choice(
        "--format",
        ["seven-a-side", "five-a-side", "frame-practice"],
        default="seven-a-side",
    )
    book_court.purpose_choice()
    book_court.choice("--division", ["mixed", "junior", "masters"], default="mixed")
    book_court.level_choice()
    book_court.optional("--coach", "--referee", "--second-referee")
    book_court.optional_int("--youngest-age", "--wind-knots", "--extra-time-minutes", default=0)
    book_court.choice("--ball-size", ["size-0", "size-1", "size-2"], default="size-2")
    book_court.optional_int("--periods", default=3)
    book_court.optional_int("--period-minutes", default=15)
    book_court.optional_int("--frames-used", default=2)
    book_court.optional_int("--max-passes", default=3)
    book_court.optional_int("--balls-used", default=1)
    book_court.optional_int("--bibs-used", "--knee-pads-used", "--shoes-used", default=0)
    booking_leaves(tchoukball, "tchoukball")
