"""Wellness bookings: massage rooms."""

from __future__ import annotations

from moorwise import massage
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_wellness_commands(commands: Subparsers) -> None:
    actions, add_room, book_room = sport_leaves(commands, "massage", "room", guests="guests")
    add_room.choice("--kind", massage.ROOM_KINDS, default="single")
    add_room.required_int("--capacity", "--tables", "--hourly-cents", "--deposit-cents")
    add_room.optional_int("--showers", "--aromatherapy-cents", default=0)
    add_room.flag("--heated-tables", "--aromatherapy")
    add_room.optional_int("--temperature-c", default=24)
    book_room.choice(
        "--treatment",
        massage.TREATMENTS,
        default="swedish",
    )
    book_room.choice("--pressure", massage.PRESSURES, default="medium")
    book_room.optional("--therapist")
    book_room.optional_int("--tables-used", default=1)
    book_room.optional_int("--showers-used", "--aromatherapy-packs", default=0)
    booking_leaves(actions, "massage")
