"""Lacrosse field bookings parser leaves."""

from __future__ import annotations

from moorwise import lacrosse
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_lacrosse_commands(commands: Subparsers) -> None:
    actions, add_field, book_field = sport_leaves(commands, "lacrosse", "field")
    add_field.choice("--kind", lacrosse.FIELD_KINDS, default="outdoor")
    add_field.choice(
        "--surface",
        lacrosse.SURFACES,
        default="turf",
    )
    add_field.optional_int(
        "--capacity=24 --length-cm=10000 --width-cm=5500 --ceiling-cm",
        "--spectator-seats --goals=2",
    )
    add_field.flag("--floodlit --scoreboard --shot-clock --boards")
    add_field.optional_int(
        "--balls-available --stick-sets --helmet-sets " "--glove-pairs --goalie-sets"
    )
    add_field.required_int("--hourly-cents --deposit-cents")
    add_field.optional_int(
        "--ball-cents --stick-cents --helmet-cents --glove-cents " "--goalie-cents"
    )
    book_field.choice("--format", lacrosse.FORMATS, default="tens")
    book_field.purpose_choice()
    book_field.choice("--division", lacrosse.DIVISIONS, default="men")
    book_field.choice("--contact", lacrosse.CONTACTS, default="full")
    book_field.level_choice()
    book_field.optional("--coach --referee")
    book_field.optional_int(
        "--youngest-age --wind-knots --periods=4 --period-minutes=12 --goals-used=2",
        "--balls-used=2 --sticks-used --helmets-used --gloves-used --goalie-sets-used",
    )
    booking_leaves(actions, "lacrosse")
