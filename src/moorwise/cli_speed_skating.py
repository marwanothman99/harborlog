"""Speed skating oval bookings parser leaves."""

from __future__ import annotations

from moorwise import speed_skating
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_speed_skating_commands(commands: Subparsers) -> None:
    actions, add_oval, book_oval = sport_leaves(commands, "speed-skating", "oval", guests="skaters")
    add_oval.choice("--kind", speed_skating.OVAL_KINDS, default="indoor")
    add_oval.choice("--oval-size", speed_skating.OVAL_SIZES, default="championship")
    add_oval.choice("--surface", speed_skating.SURFACES, default="artificial-ice")
    add_oval.required_int("--capacity", "--length-cm", "--width-cm")
    add_oval.optional_int("--ceiling-cm", "--spectator-seats", "--changing-rooms", default=0)
    add_oval.optional_int("--lanes", default=2)
    add_oval.flag(
        "--floodlit",
        "--scoreboard",
        "--timing-system",
        "--photo-finish",
        "--safety-padding",
        "--resurfacer",
    )
    add_oval.optional_int(
        "--skate-pairs",
        "--helmet-sets",
        "--glove-sets",
        "--suit-sets",
        "--timing-chips",
        default=0,
    )
    add_oval.required_int("--hourly-cents", "--deposit-cents")
    add_oval.optional_int(
        "--skate-cents",
        "--helmet-cents",
        "--glove-cents",
        "--suit-cents",
        "--chip-cents",
        default=0,
    )
    book_oval.choice("--format", speed_skating.FORMATS, default="long-track")
    book_oval.choice("--purpose", speed_skating.PURPOSES, default="race")
    book_oval.choice("--division", speed_skating.DIVISIONS, default="men")
    book_oval.level_choice()
    book_oval.optional("--coach", "--referee", "--timekeeper", "--starter")
    book_oval.optional_int("--youngest-age", "--wind-knots", default=0)
    book_oval.optional_int("--distance-m", default=1500)
    book_oval.optional_int("--heats", default=1)
    book_oval.optional_int("--lanes-used", default=2)
    book_oval.flag("--ice-resurfaced")
    book_oval.optional_int(
        "--skates-used",
        "--helmets-used",
        "--gloves-used",
        "--suits-used",
        "--chips-used",
        default=0,
    )
    booking_leaves(actions, "speed-skating")
