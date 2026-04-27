"""Curling sheet bookings parser leaves."""

from __future__ import annotations

from moorwise import curling
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_curling_commands(commands: Subparsers) -> None:
    actions, add_sheet, book_sheet = sport_leaves(commands, "curling", "sheet")
    add_sheet.choice("--kind", curling.SHEET_KINDS, default="indoor")
    add_sheet.choice("--sheet-size", curling.SHEET_SIZES, default="championship")
    add_sheet.choice("--surface", curling.SURFACES, default="artificial-ice")
    add_sheet.required_int("--capacity --length-cm --width-cm")
    add_sheet.optional_int("--ceiling-cm --spectator-seats --changing-rooms --houses=2")
    add_sheet.flag("--floodlit --scoreboard --pebbler --hacks")
    add_sheet.optional_int(
        "--stones-available --broom-sets --shoe-pairs "
        "--slider-sets --gripper-sets --stabilizer-sets "
        "--helmet-sets",
    )
    add_sheet.required_int("--hourly-cents --deposit-cents")
    add_sheet.optional_int(
        "--stone-cents --broom-cents --shoe-cents --slider-cents "
        "--gripper-cents --stabilizer-cents --helmet-cents",
    )
    book_sheet.match_choices(
        curling.FORMATS, curling.DIVISIONS, format_default="four-a-side", division_default="mixed"
    )
    book_sheet.optional("--coach --referee --umpire")
    book_sheet.optional_int("--youngest-age --extra-ends --wind-knots")
    book_sheet.flag("--draw-shot --ice-prepared")
    book_sheet.optional_int(
        "--game-ends=8 --end-minutes=15 --houses-used=2 --stones-used=16",
        "--brooms-used --shoes-used --sliders-used --grippers-used --stabilizers-used",
        "--helmets-used",
    )
    booking_leaves(actions, "curling")
