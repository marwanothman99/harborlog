"""Spinning studio bookings parser leaves."""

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


def add_spinning_commands(
    commands: argparse._SubParsersAction,  # type: ignore[type-arg]
) -> None:
    spinning, add_studio, book_studio = venue_group(
        commands,
        "spinning",
        "spinning studios",
        unit="studio",
        label="spinning studio",
        guests="riders",
        list_filters=("--status", "--kind"),
        book_required_ints=("--bikes-used",),
    )
    choice(add_studio, "--kind", ["rhythm", "endurance", "mixed"], default="mixed")
    required_int(add_studio, "--capacity", "--bikes", "--hourly-cents", "--deposit-cents")
    optional_int(add_studio, "--screens", "--fans", "--heart-monitors", "--shoe-pairs", default=0)
    optional_int(add_studio, "--monitor-cents", "--shoe-cents", default=0)
    choice(
        book_studio,
        "--style",
        ["rhythm", "endurance", "hiit", "recovery"],
        default="recovery",
    )
    level_choice(book_studio)
    optional(book_studio, "--instructor")
    optional_int(book_studio, "--monitors-used", "--shoes-used", default=0)
    booking_leaves(spinning, "spinning")
