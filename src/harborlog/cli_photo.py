"""Photo studio bookings: parser leaves.

Split out of the jobs/leisure parser modules, which are at the
module line cap; the command itself is dispatched with the other
venue families in ``handlers_leisure``.
"""

from __future__ import annotations

from harborlog import photo
from harborlog.cli_common import Subparsers, booking_leaves, venue_leaves


def add_photo_commands(commands: Subparsers) -> None:
    actions, add_studio, book = venue_leaves(
        commands,
        "photo-studio",
        "photo studios",
        unit="studio",
        label="photo studio",
        guests="subjects",
    )
    add_studio.choice(
        "--kind",
        photo.STUDIO_KINDS,
        default="studio",
    )
    add_studio.required_int("--capacity")
    add_studio.optional_int(
        "--backdrops --strobes --changing-rooms --photographer-hourly-cents", "--retouch-cents"
    )
    book.choice(
        "--purpose",
        photo.PURPOSES,
        default="portrait",
    )
    book.optional_int("--backdrops-used --strobes-used --changing-rooms-used " "--retouches")
    book.flag("--photographer")
    booking_leaves(actions, "photo studio")
