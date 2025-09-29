"""Photo studio bookings: parser leaves.

Split out of the jobs/leisure parser modules, which are at the
module line cap; the command itself is dispatched with the other
venue families in ``handlers_leisure``.
"""

from __future__ import annotations

import argparse

from moorwise.cli_common import (
    booking_leaves,
    choice,
    flag,
    optional_int,
    required_int,
    venue_group,
)


def add_photo_commands(
    commands: argparse._SubParsersAction,  # type: ignore[type-arg]
) -> None:
    photo, add_studio, book = venue_group(
        commands,
        "photo-studio",
        "photo studios",
        unit="studio",
        label="photo studio",
        guests="subjects",
        list_filters=("--status", "--kind"),
    )
    choice(
        add_studio,
        "--kind",
        ["daylight", "studio", "darkroom", "product"],
        default="studio",
    )
    required_int(add_studio, "--capacity", "--hourly-cents", "--deposit-cents")
    optional_int(add_studio, "--backdrops", "--strobes", "--changing-rooms", default=0)
    optional_int(add_studio, "--photographer-hourly-cents", "--retouch-cents", default=0)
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
