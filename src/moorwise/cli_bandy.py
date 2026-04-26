"""Bandy rink bookings parser leaves."""

from __future__ import annotations

from moorwise import bandy
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_bandy_commands(commands: Subparsers) -> None:
    actions, add_rink, book_rink = sport_leaves(commands, "bandy", "rink")
    add_rink.choice("--kind", bandy.RINK_KINDS, default="outdoor")
    add_rink.choice(
        "--surface",
        bandy.SURFACES,
        default="artificial-ice",
    )
    add_rink.required_int("--capacity --length-cm --width-cm")
    add_rink.optional_int(
        "--ceiling-cm --spectator-seats --changing-rooms --penalty-boxes --goals=2"
    )
    add_rink.flag("--floodlit --scoreboard --goal-nets --boards --resurfacer")
    add_rink.optional_int(
        "--balls-available --stick-sets --helmet-sets --bib-sets " "--skate-pairs --keeper-kits",
    )
    add_rink.required_int("--hourly-cents --deposit-cents")
    add_rink.optional_int(
        "--ball-cents --stick-cents --helmet-cents --bib-cents " "--skate-cents --keeper-kit-cents",
    )
    book_rink.match_choices(
        bandy.FORMATS, bandy.DIVISIONS, format_default="eleven-a-side", division_default="men"
    )
    book_rink.optional("--coach --referee --linesman")
    book_rink.optional_int("--youngest-age --extra-time-minutes --wind-knots")
    book_rink.flag("--penalty-strokes --sin-bin --ice-resurfaced")
    book_rink.optional_int(
        "--halves=2 --half-minutes=45 --goals-used=2 --balls-used=1 --sticks-used",
        "--helmets-used --bibs-used --skates-used --keeper-kits-used",
    )
    booking_leaves(actions, "bandy")
