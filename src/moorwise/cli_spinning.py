"""Spinning studio bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_spinning_commands(commands: Subparsers) -> None:
    spinning, add_studio, book_studio = sport_leaves(
        commands,
        "spinning",
        "studio",
        guests="riders",
        book_required_ints=("--bikes-used",),
    )
    add_studio.choice("--kind", ["rhythm", "endurance", "mixed"], default="mixed")
    add_studio.required_int("--capacity", "--bikes", "--hourly-cents", "--deposit-cents")
    add_studio.optional_int("--screens", "--fans", "--heart-monitors", "--shoe-pairs", default=0)
    add_studio.optional_int("--monitor-cents", "--shoe-cents", default=0)
    book_studio.choice(
        "--style",
        ["rhythm", "endurance", "hiit", "recovery"],
        default="recovery",
    )
    book_studio.level_choice()
    book_studio.optional("--instructor")
    book_studio.optional_int("--monitors-used", "--shoes-used", default=0)
    booking_leaves(spinning, "spinning")
