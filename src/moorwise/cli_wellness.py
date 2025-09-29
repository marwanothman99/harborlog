"""Wellness bookings: massage rooms."""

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


def add_wellness_commands(
    commands: argparse._SubParsersAction,  # type: ignore[type-arg]
) -> None:
    massage, add_room, book_room = venue_group(
        commands,
        "massage",
        "massage rooms",
        unit="room",
        label="massage room",
        guests="guests",
        list_filters=("--status", "--kind"),
    )
    choice(add_room, "--kind", ["single", "couples", "suite"], default="single")
    required_int(add_room, "--capacity", "--tables", "--hourly-cents", "--deposit-cents")
    optional_int(add_room, "--showers", "--aromatherapy-cents", default=0)
    flag(add_room, "--heated-tables")
    flag(add_room, "--aromatherapy")
    optional_int(add_room, "--temperature-c", default=24)
    choice(
        book_room,
        "--treatment",
        ["swedish", "deep-tissue", "sports", "hot-stone", "prenatal", "reflexology"],
        default="swedish",
    )
    choice(book_room, "--pressure", ["light", "medium", "firm"], default="medium")
    optional(book_room, "--therapist")
    optional_int(book_room, "--tables-used", default=1)
    optional_int(book_room, "--showers-used", "--aromatherapy-packs", default=0)
    booking_leaves(massage, "massage")
