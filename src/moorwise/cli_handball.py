"""Handball court bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import Subparsers, booking_leaves, venue_leaves


def add_handball_commands(commands: Subparsers) -> None:
    handball, add_court, book_court = venue_leaves(
        commands,
        "handball",
        "handball courts",
        unit="court",
        label="handball court",
        guests="players",
    )
    add_court.choice("--kind", ["indoor", "beach", "outdoor"], default="indoor")
    add_court.choice("--court-size", ["full", "beach", "half"], default="full")
    add_court.choice(
        "--surface",
        ["wood", "synthetic", "sand", "asphalt"],
        default="synthetic",
    )
    add_court.required_int("--capacity", "--length-cm")
    add_court.optional_int("--ceiling-cm", "--spectator-seats", default=0)
    add_court.optional_int("--goals", default=2)
    add_court.flag("--floodlit", "--scoreboard", "--suspension-clock", "--resin-allowed")
    add_court.optional_int(
        "--balls-available", "--bib-sets", "--shoe-pairs", "--glove-pairs", default=0
    )
    add_court.required_int("--hourly-cents", "--deposit-cents")
    add_court.optional_int(
        "--ball-cents", "--bib-cents", "--shoe-cents", "--glove-cents", default=0
    )
    book_court.choice(
        "--format",
        ["7v7", "6v6", "beach-4v4", "goalkeeper-practice"],
        default="7v7",
    )
    book_court.purpose_choice()
    book_court.level_choice()
    book_court.optional("--coach", "--referee", "--timekeeper")
    book_court.optional_int("--youngest-age", "--wind-knots", default=0)
    book_court.choice(
        "--ball-size",
        ["size-0", "size-1", "size-2", "size-3"],
        default="size-3",
    )
    book_court.optional_int("--periods", default=2)
    book_court.optional_int("--period-minutes", default=30)
    book_court.optional_int("--goals-used", default=2)
    book_court.choice(
        "--defense",
        ["6-0", "5-1", "3-2-1", "man-to-man", "none"],
        default="6-0",
    )
    book_court.flag("--resin-used")
    book_court.optional_int("--balls-used", default=1)
    book_court.optional_int("--bibs-used", "--shoes-used", "--gloves-used", default=0)
    booking_leaves(handball, "handball")
