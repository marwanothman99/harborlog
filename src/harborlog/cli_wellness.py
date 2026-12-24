"""Wellness bookings: massage rooms."""

from __future__ import annotations

from harborlog import massage
from harborlog.cli_common import Subparsers, sport_leaves


def add_wellness_commands(commands: Subparsers) -> None:
    actions, add_room, book_room = sport_leaves(commands, "massage", "room", guests="guests")
    add_room.choice("--kind", massage.ROOM_KINDS, default="single")
    add_room.required_int("--capacity --tables")
    add_room.optional_int("--showers --aromatherapy-cents")
    add_room.flag("--heated-tables --aromatherapy")
    add_room.optional_int("--temperature-c", default=24)
    book_room.choice(
        "--treatment",
        massage.TREATMENTS,
        default="swedish",
    )
    book_room.choice("--pressure", massage.PRESSURES, default="medium")
    book_room.optional("--therapist")
    book_room.optional_int("--tables-used=1 --showers-used --aromatherapy-packs")
