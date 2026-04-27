"""Archery range bookings parser leaves."""

from __future__ import annotations

from moorwise import archery
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_archery_commands(commands: Subparsers) -> None:
    actions, add_range, book_range = sport_leaves(commands, "archery", "range", guests="archers")
    add_range.choice("--kind", archery.RANGE_KINDS, default="outdoor")
    add_range.required_int("--capacity --lanes --max-distance-m")
    add_range.optional_int("--target-faces --bow-sets --arm-guard-sets")
    add_range.flag("--floodlit")
    add_range.required_int("--hourly-cents --deposit-cents")
    add_range.optional_int("--bow-cents --arm-guard-cents --face-cents")
    book_range.choice(
        "--discipline",
        archery.DISCIPLINES,
        default="recurve",
    )
    book_range.choice("--purpose", archery.PURPOSES, default="practice")
    book_range.level_choice()
    book_range.optional("--instructor")
    book_range.optional_int(
        "--distance-m=18 --lanes-used=1 --faces-used=1 --bows-used --arm-guards-used",
        "--youngest-age",
    )
    booking_leaves(actions, "archery", article="an")
