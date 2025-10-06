"""Fencing hall bookings parser leaves."""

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


def add_fencing_commands(
    commands: argparse._SubParsersAction,  # type: ignore[type-arg]
) -> None:
    fencing, add_hall, book_hall = venue_group(
        commands,
        "fencing",
        "fencing halls",
        unit="hall",
        label="fencing hall",
        guests="fencers",
        list_filters=("--status", "--kind"),
    )
    choice(add_hall, "--kind", ["foil", "epee", "sabre", "mixed"], default="mixed")
    required_int(add_hall, "--capacity", "--pistes")
    choice(add_hall, "--floor", ["sprung", "metal", "vinyl"], default="sprung")
    flag(add_hall, "--electric")
    optional_int(add_hall, "--scoring-boxes", "--mask-sets", "--jacket-sets", default=0)
    optional_int(add_hall, "--weapon-sets", default=0)
    required_int(add_hall, "--hourly-cents", "--deposit-cents")
    optional_int(add_hall, "--mask-cents", "--jacket-cents", "--weapon-cents", default=0)
    choice(book_hall, "--weapon", ["foil", "epee", "sabre"], default="foil")
    choice(book_hall, "--format", ["bout", "lesson", "training", "tournament"], default="training")
    level_choice(book_hall)
    optional(book_hall, "--coach")
    optional_int(book_hall, "--youngest-age", default=0)
    optional_int(book_hall, "--pistes-used", default=1)
    optional_int(
        book_hall,
        "--scoring-boxes-used",
        "--masks-used",
        "--jackets-used",
        "--weapons-used",
        default=0,
    )
    booking_leaves(fencing, "fencing")
