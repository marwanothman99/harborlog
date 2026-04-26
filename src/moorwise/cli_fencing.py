"""Fencing hall bookings parser leaves."""

from __future__ import annotations

from moorwise import fencing
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_fencing_commands(commands: Subparsers) -> None:
    actions, add_hall, book_hall = sport_leaves(commands, "fencing", "hall", guests="fencers")
    add_hall.choice("--kind", fencing.HALL_KINDS, default="mixed")
    add_hall.required_int("--capacity --pistes")
    add_hall.choice("--floor", fencing.FLOORS, default="sprung")
    add_hall.flag("--electric")
    add_hall.optional_int("--scoring-boxes --mask-sets --jacket-sets --weapon-sets")
    add_hall.required_int("--hourly-cents --deposit-cents")
    add_hall.optional_int("--mask-cents --jacket-cents --weapon-cents")
    book_hall.choice("--weapon", fencing.WEAPONS, default="foil")
    book_hall.choice("--format", fencing.FORMATS, default="training")
    book_hall.level_choice()
    book_hall.optional("--coach")
    book_hall.optional_int(
        "--youngest-age --pistes-used=1 --scoring-boxes-used --masks-used",
        "--jackets-used --weapons-used",
    )
    booking_leaves(actions, "fencing")
