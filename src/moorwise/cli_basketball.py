"""Basketball court bookings parser leaves."""

from __future__ import annotations

import argparse

from moorwise.cli_common import (
    booking_leaves,
    choice,
    flag,
    level_choice,
    optional,
    optional_int,
    required_int,
    venue_group,
)


def add_basketball_commands(
    commands: argparse._SubParsersAction,  # type: ignore[type-arg]
) -> None:
    basketball, add_court, book_court = venue_group(
        commands,
        "basketball",
        "basketball courts",
        unit="court",
        label="basketball court",
        guests="players",
        list_filters=("--status", "--kind"),
    )
    choice(add_court, "--kind", ["indoor", "outdoor"], default="indoor")
    choice(add_court, "--court-size", ["full", "half"], default="full")
    choice(
        add_court,
        "--surface",
        ["maple", "synthetic", "asphalt", "concrete"],
        default="synthetic",
    )
    required_int(add_court, "--capacity", "--length-cm")
    optional_int(add_court, "--ceiling-cm", "--spectator-seats", default=0)
    optional_int(add_court, "--hoops", default=2)
    flag(add_court, "--floodlit", "--scoreboard", "--shot-clock")
    optional_int(add_court, "--balls-available", "--bib-sets", "--shoe-pairs", default=0)
    required_int(add_court, "--hourly-cents", "--deposit-cents")
    optional_int(add_court, "--ball-cents", "--bib-cents", "--shoe-cents", default=0)
    choice(book_court, "--format", ["3x3", "5v5", "shootaround"], default="5v5")
    choice(
        book_court,
        "--purpose",
        ["match", "practice", "coaching", "tournament"],
        default="match",
    )
    level_choice(book_court)
    optional(book_court, "--coach", "--referee")
    optional_int(book_court, "--youngest-age", "--wind-knots", default=0)
    choice(book_court, "--ball-size", ["youth", "women", "men"], default="men")
    optional_int(book_court, "--periods", default=4)
    optional_int(book_court, "--period-minutes", default=10)
    optional_int(book_court, "--hoops-used", default=2)
    optional_int(book_court, "--balls-used", default=1)
    optional_int(book_court, "--bibs-used", "--shoes-used", default=0)
    booking_leaves(basketball, "basketball")
