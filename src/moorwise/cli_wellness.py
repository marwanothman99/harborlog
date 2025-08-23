"""Wellness bookings: massage rooms."""

from __future__ import annotations

import argparse

from moorwise.cli_common import (
    actions,
    booking_leaves,
    choice,
    flag,
    id_leaf,
    list_action,
    optional,
    optional_int,
    required,
    required_int,
    status_leaf,
    subcommand,
)


def add_wellness_commands(
    commands: argparse._SubParsersAction,  # type: ignore[type-arg]
) -> None:
    massage = actions(subcommand(commands, "massage", "massage rooms"))
    add_room = massage.add_parser("add-room", help="add a massage room")
    required(add_room, "--code", "--name")
    choice(add_room, "--kind", ["single", "couples", "suite"], default="single")
    required_int(add_room, "--capacity", "--tables", "--hourly-cents", "--deposit-cents")
    optional_int(add_room, "--showers", "--aromatherapy-cents", default=0)
    flag(add_room, "--heated-tables")
    flag(add_room, "--aromatherapy")
    optional_int(add_room, "--temperature-c", default=24)
    rooms = list_action(massage, "rooms", "list massage rooms")
    optional(rooms, "--status", "--kind")
    id_leaf(massage, "show-room", "show one massage room")
    status_leaf(massage, "room-status", "set massage room status")
    book_room = massage.add_parser("book", help="book a massage room")
    required_int(book_room, "--room", "--customer", "--guests")
    required(book_room, "--starts", "--ends")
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
