"""Squash court bookings parser leaves."""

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


def add_squash_commands(
    commands: argparse._SubParsersAction,  # type: ignore[type-arg]
) -> None:
    squash, add_court, book_court = venue_group(
        commands,
        "squash",
        "squash courts",
        unit="court",
        label="squash court",
        guests="players",
        list_filters=("--status", "--kind"),
    )
    choice(add_court, "--kind", ["singles", "doubles"], default="singles")
    required_int(add_court, "--width-cm")
    choice(add_court, "--back-wall", ["glass", "plaster"], default="plaster")
    choice(add_court, "--floor", ["maple", "synthetic"], default="maple")
    optional_int(add_court, "--spectator-seats", default=0)
    flag(add_court, "--air-conditioned")
    optional_int(add_court, "--racket-sets", "--eyewear-sets", "--balls-available", default=0)
    required_int(add_court, "--hourly-cents", "--deposit-cents")
    optional_int(add_court, "--racket-cents", "--ball-cents", "--eyewear-cents", default=0)
    choice(book_court, "--format", ["singles", "doubles"], default="singles")
    choice(book_court, "--purpose", ["match", "practice", "coaching"], default="match")
    choice(book_court, "--scoring", ["par-11", "english-9"], default="par-11")
    optional_int(book_court, "--best-of", default=5)
    optional(book_court, "--coach")
    optional_int(book_court, "--youngest-age", default=0)
    optional_int(book_court, "--rackets-used", "--eyewear-used", default=0)
    optional_int(book_court, "--balls-used", default=1)
    booking_leaves(squash, "squash")
