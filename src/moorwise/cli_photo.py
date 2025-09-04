"""Photo studio bookings: parser leaves.

Split out of the jobs/leisure parser modules, which are at the
module line cap; the command itself is dispatched with the other
venue families in ``handlers_leisure``.
"""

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


def add_photo_commands(
    commands: argparse._SubParsersAction,  # type: ignore[type-arg]
) -> None:
    photo = actions(subcommand(commands, "photo-studio", "photo studios"))
    add_studio = photo.add_parser("add-studio", help="add a photo studio")
    required(add_studio, "--code", "--name")
    choice(
        add_studio,
        "--kind",
        ["daylight", "studio", "darkroom", "product"],
        default="studio",
    )
    required_int(add_studio, "--capacity", "--hourly-cents", "--deposit-cents")
    optional_int(add_studio, "--backdrops", "--strobes", "--changing-rooms", default=0)
    optional_int(add_studio, "--photographer-hourly-cents", "--retouch-cents", default=0)
    studios = list_action(photo, "studios", "list photo studios")
    optional(studios, "--status", "--kind")
    id_leaf(photo, "show-studio", "show one photo studio")
    status_leaf(photo, "studio-status", "set photo studio status")
    book = photo.add_parser("book", help="book a photo studio")
    required_int(book, "--studio", "--customer", "--subjects")
    required(book, "--starts", "--ends")
    choice(
        book,
        "--purpose",
        ["portrait", "product", "fashion", "family", "headshot"],
        default="portrait",
    )
    optional_int(
        book,
        "--backdrops-used",
        "--strobes-used",
        "--changing-rooms-used",
        "--retouches",
        default=0,
    )
    flag(book, "--photographer")
    booking_leaves(photo, "photo studio")
