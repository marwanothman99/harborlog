"""Handball court bookings parser leaves."""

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


def add_handball_commands(commands: Subparsers) -> None:
    handball, add_court, book_court = venue_group(
        commands,
        "handball",
        "handball courts",
        unit="court",
        label="handball court",
        guests="players",
    )
    choice(add_court, "--kind", ["indoor", "beach", "outdoor"], default="indoor")
    choice(add_court, "--court-size", ["full", "beach", "half"], default="full")
    choice(
        add_court,
        "--surface",
        ["wood", "synthetic", "sand", "asphalt"],
        default="synthetic",
    )
    required_int(add_court, "--capacity", "--length-cm")
    optional_int(add_court, "--ceiling-cm", "--spectator-seats", default=0)
    optional_int(add_court, "--goals", default=2)
    flag(add_court, "--floodlit", "--scoreboard", "--suspension-clock", "--resin-allowed")
    optional_int(
        add_court, "--balls-available", "--bib-sets", "--shoe-pairs", "--glove-pairs", default=0
    )
    required_int(add_court, "--hourly-cents", "--deposit-cents")
    optional_int(
        add_court, "--ball-cents", "--bib-cents", "--shoe-cents", "--glove-cents", default=0
    )
    choice(
        book_court,
        "--format",
        ["7v7", "6v6", "beach-4v4", "goalkeeper-practice"],
        default="7v7",
    )
    choice(
        book_court,
        "--purpose",
        ["match", "practice", "coaching", "tournament"],
        default="match",
    )
    level_choice(book_court)
    optional(book_court, "--coach", "--referee", "--timekeeper")
    optional_int(book_court, "--youngest-age", "--wind-knots", default=0)
    choice(
        book_court,
        "--ball-size",
        ["size-0", "size-1", "size-2", "size-3"],
        default="size-3",
    )
    optional_int(book_court, "--periods", default=2)
    optional_int(book_court, "--period-minutes", default=30)
    optional_int(book_court, "--goals-used", default=2)
    choice(
        book_court,
        "--defense",
        ["6-0", "5-1", "3-2-1", "man-to-man", "none"],
        default="6-0",
    )
    flag(book_court, "--resin-used")
    optional_int(book_court, "--balls-used", default=1)
    optional_int(book_court, "--bibs-used", "--shoes-used", "--gloves-used", default=0)
    booking_leaves(handball, "handball")
