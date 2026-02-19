"""Rowing erg studio bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import Subparsers, booking_leaves, venue_leaves


def add_rowing_commands(commands: Subparsers) -> None:
    rowing, add_studio, book_studio = venue_leaves(
        commands,
        "rowing",
        "rowing erg studios",
        unit="studio",
        label="rowing studio",
        guests="rowers",
        book_required_ints=("--ergs-used",),
    )
    add_studio.choice("--kind", ["air", "water", "mixed"], default="mixed")
    add_studio.required_int("--capacity", "--hourly-cents", "--deposit-cents")
    add_studio.optional_int(
        "--air-ergs",
        "--water-ergs",
        "--sliders",
        "--screens",
        "--heart-monitors",
        "--seat-pads",
        default=0,
    )
    add_studio.optional_int("--monitor-cents", "--seat-pad-cents", default=0)
    book_studio.choice(
        "--format",
        ["steady", "intervals", "test", "race", "technique"],
        default="steady",
    )
    book_studio.level_choice()
    book_studio.optional("--coach")
    book_studio.optional_int(
        "--youngest-age",
        "--target-rate-spm",
        "--target-split-seconds",
        "--sliders-used",
        "--monitors-used",
        "--seat-pads-used",
        default=0,
    )
    booking_leaves(rowing, "rowing")
