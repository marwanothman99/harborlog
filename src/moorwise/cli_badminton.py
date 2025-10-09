"""Badminton court bookings parser leaves."""

from __future__ import annotations

import argparse

from moorwise.cli_common import (
    booking_leaves,
    choice,
    flag,
    optional,
    optional_int,
    required_int,
    venue_group,
)


def add_badminton_commands(
    commands: argparse._SubParsersAction,  # type: ignore[type-arg]
) -> None:
    badminton, add_court, book_court = venue_group(
        commands,
        "badminton",
        "badminton courts",
        unit="court",
        label="badminton court",
        guests="players",
        list_filters=("--status", "--kind"),
    )
    choice(add_court, "--kind", ["indoor", "outdoor"], default="indoor")
    choice(add_court, "--surface", ["sprung-wood", "synthetic", "acrylic"], default="synthetic")
    optional_int(add_court, "--ceiling-cm", "--spectator-seats", default=0)
    flag(add_court, "--air-conditioned")
    optional_int(add_court, "--racket-sets", "--shoe-pairs", "--shuttles-available", default=0)
    required_int(add_court, "--hourly-cents", "--deposit-cents")
    optional_int(add_court, "--racket-cents", "--shuttle-cents", "--shoe-cents", default=0)
    choice(book_court, "--format", ["singles", "doubles", "mixed-doubles"], default="singles")
    choice(book_court, "--purpose", ["match", "practice", "coaching"], default="match")
    choice(book_court, "--scoring", ["rally-21", "rally-15"], default="rally-21")
    optional_int(book_court, "--best-of", default=3)
    optional(book_court, "--coach")
    choice(book_court, "--shuttle-type", ["feather", "nylon"], default="nylon")
    optional_int(book_court, "--wind-knots", default=0)
    optional_int(book_court, "--rackets-used", "--shoes-used", default=0)
    optional_int(book_court, "--shuttles-used", default=1)
    booking_leaves(badminton, "badminton")
