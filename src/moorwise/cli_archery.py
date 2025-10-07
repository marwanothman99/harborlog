"""Archery range bookings parser leaves."""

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


def add_archery_commands(
    commands: argparse._SubParsersAction,  # type: ignore[type-arg]
) -> None:
    archery, add_range, book_range = venue_group(
        commands,
        "archery",
        "archery ranges",
        unit="range",
        label="archery range",
        guests="archers",
        list_filters=("--status", "--kind"),
    )
    choice(add_range, "--kind", ["indoor", "outdoor", "field"], default="outdoor")
    required_int(add_range, "--capacity", "--lanes", "--max-distance-m")
    optional_int(add_range, "--target-faces", "--bow-sets", "--arm-guard-sets", default=0)
    flag(add_range, "--floodlit")
    required_int(add_range, "--hourly-cents", "--deposit-cents")
    optional_int(add_range, "--bow-cents", "--arm-guard-cents", "--face-cents", default=0)
    choice(
        book_range,
        "--discipline",
        ["recurve", "compound", "barebow", "longbow"],
        default="recurve",
    )
    choice(book_range, "--purpose", ["practice", "coaching", "competition"], default="practice")
    level_choice(book_range)
    optional(book_range, "--instructor")
    optional_int(book_range, "--distance-m", default=18)
    optional_int(book_range, "--lanes-used", "--faces-used", default=1)
    optional_int(book_range, "--bows-used", "--arm-guards-used", "--youngest-age", default=0)
    booking_leaves(archery, "archery", article="an")
