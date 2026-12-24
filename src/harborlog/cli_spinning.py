"""Spinning studio bookings parser leaves."""

from __future__ import annotations

from harborlog import spinning
from harborlog.cli_common import Subparsers, sport_leaves


def add_spinning_commands(commands: Subparsers) -> None:
    actions, add_studio, book_studio = sport_leaves(
        commands,
        "spinning",
        "studio",
        guests="riders",
        book_required_ints=("--bikes-used",),
    )
    add_studio.choice("--kind", spinning.STUDIO_KINDS, default="mixed")
    add_studio.required_int("--capacity --bikes")
    add_studio.optional_int(
        "--screens --fans --heart-monitors --shoe-pairs --monitor-cents --shoe-cents"
    )
    book_studio.choice(
        "--style",
        spinning.STYLES,
        default="recovery",
    )
    book_studio.level_choice()
    book_studio.optional("--instructor")
    book_studio.optional_int("--monitors-used --shoes-used")
