"""Rowing erg studio bookings parser leaves."""

from __future__ import annotations

import argparse

from moorwise.cli_common import (
    booking_leaves,
    choice,
    level_choice,
    optional,
    optional_int,
    required_int,
    venue_group,
)


def add_rowing_commands(
    commands: argparse._SubParsersAction,  # type: ignore[type-arg]
) -> None:
    rowing, add_studio, book_studio = venue_group(
        commands,
        "rowing",
        "rowing erg studios",
        unit="studio",
        label="rowing studio",
        guests="rowers",
        list_filters=("--status", "--kind"),
        book_required_ints=("--ergs-used",),
    )
    choice(add_studio, "--kind", ["air", "water", "mixed"], default="mixed")
    required_int(add_studio, "--capacity", "--hourly-cents", "--deposit-cents")
    optional_int(
        add_studio,
        "--air-ergs",
        "--water-ergs",
        "--sliders",
        "--screens",
        "--heart-monitors",
        "--seat-pads",
        default=0,
    )
    optional_int(add_studio, "--monitor-cents", "--seat-pad-cents", default=0)
    choice(
        book_studio,
        "--format",
        ["steady", "intervals", "test", "race", "technique"],
        default="steady",
    )
    level_choice(book_studio)
    optional(book_studio, "--coach")
    optional_int(
        book_studio,
        "--youngest-age",
        "--target-rate-spm",
        "--target-split-seconds",
        "--sliders-used",
        "--monitors-used",
        "--seat-pads-used",
        default=0,
    )
    booking_leaves(rowing, "rowing")
