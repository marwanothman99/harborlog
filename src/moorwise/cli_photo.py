"""Photo studio bookings: parser leaves.

Split out of the jobs/leisure parser modules, which are at the
module line cap; the command itself is dispatched with the other
venue families in ``handlers_leisure``.
"""

from __future__ import annotations

from moorwise.cli_common import Subparsers, booking_leaves, venue_leaves


def add_photo_commands(commands: Subparsers) -> None:
    photo, add_studio, book = venue_leaves(
        commands,
        "photo-studio",
        "photo studios",
        unit="studio",
        label="photo studio",
        guests="subjects",
    )
    add_studio.choice(
        "--kind",
        ["daylight", "studio", "darkroom", "product"],
        default="studio",
    )
    add_studio.required_int("--capacity", "--hourly-cents", "--deposit-cents")
    add_studio.optional_int("--backdrops", "--strobes", "--changing-rooms", default=0)
    add_studio.optional_int("--photographer-hourly-cents", "--retouch-cents", default=0)
    book.choice(
        "--purpose",
        ["portrait", "product", "fashion", "family", "headshot"],
        default="portrait",
    )
    book.optional_int(
        "--backdrops-used",
        "--strobes-used",
        "--changing-rooms-used",
        "--retouches",
        default=0,
    )
    book.flag("--photographer")
    booking_leaves(photo, "photo studio")
