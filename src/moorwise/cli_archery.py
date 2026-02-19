"""Archery range bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import Subparsers, booking_leaves, venue_leaves


def add_archery_commands(commands: Subparsers) -> None:
    archery, add_range, book_range = venue_leaves(
        commands,
        "archery",
        "archery ranges",
        unit="range",
        label="archery range",
        guests="archers",
    )
    add_range.choice("--kind", ["indoor", "outdoor", "field"], default="outdoor")
    add_range.required_int("--capacity", "--lanes", "--max-distance-m")
    add_range.optional_int("--target-faces", "--bow-sets", "--arm-guard-sets", default=0)
    add_range.flag("--floodlit")
    add_range.required_int("--hourly-cents", "--deposit-cents")
    add_range.optional_int("--bow-cents", "--arm-guard-cents", "--face-cents", default=0)
    book_range.choice(
        "--discipline",
        ["recurve", "compound", "barebow", "longbow"],
        default="recurve",
    )
    book_range.choice("--purpose", ["practice", "coaching", "competition"], default="practice")
    book_range.level_choice()
    book_range.optional("--instructor")
    book_range.optional_int("--distance-m", default=18)
    book_range.optional_int("--lanes-used", "--faces-used", default=1)
    book_range.optional_int("--bows-used", "--arm-guards-used", "--youngest-age", default=0)
    booking_leaves(archery, "archery", article="an")
