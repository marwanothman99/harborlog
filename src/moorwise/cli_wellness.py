"""Wellness bookings: massage rooms."""

from __future__ import annotations

from moorwise.cli_common import Subparsers, booking_leaves, venue_leaves


def add_wellness_commands(commands: Subparsers) -> None:
    massage, add_room, book_room = venue_leaves(
        commands,
        "massage",
        "massage rooms",
        unit="room",
        label="massage room",
    )
    add_room.choice("--kind", ["single", "couples", "suite"], default="single")
    add_room.required_int("--capacity", "--tables", "--hourly-cents", "--deposit-cents")
    add_room.optional_int("--showers", "--aromatherapy-cents", default=0)
    add_room.flag("--heated-tables", "--aromatherapy")
    add_room.optional_int("--temperature-c", default=24)
    book_room.choice(
        "--treatment",
        ["swedish", "deep-tissue", "sports", "hot-stone", "prenatal", "reflexology"],
        default="swedish",
    )
    book_room.choice("--pressure", ["light", "medium", "firm"], default="medium")
    book_room.optional("--therapist")
    book_room.optional_int("--tables-used", default=1)
    book_room.optional_int("--showers-used", "--aromatherapy-packs", default=0)
    booking_leaves(massage, "massage")
