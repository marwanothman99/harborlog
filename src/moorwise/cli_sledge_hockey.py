"""Sledge hockey rink bookings parser leaves."""

from __future__ import annotations

from moorwise import sledge_hockey
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_sledge_hockey_commands(commands: Subparsers) -> None:
    actions, add_rink, book_rink = sport_leaves(commands, "sledge-hockey", "rink")
    add_rink.choice("--kind", sledge_hockey.RINK_KINDS, default="indoor")
    add_rink.choice("--rink-size", sledge_hockey.RINK_SIZES, default="championship")
    add_rink.choice("--surface", sledge_hockey.SURFACES, default="artificial-ice")
    add_rink.required_int("--capacity --length-cm --width-cm")
    add_rink.optional_int(
        "--ceiling-cm --spectator-seats --changing-rooms --accessible-changing-rooms",
        "--penalty-boxes --goals=2",
    )
    add_rink.flag(
        "--floodlit --scoreboard --goal-nets --boards --glass --accessible-benches " "--resurfacer"
    )
    add_rink.optional_int(
        "--pucks-available --sledge-sets --stick-pair-sets "
        "--helmet-sets --glove-sets --pad-sets --keeper-kits",
    )
    add_rink.required_int("--hourly-cents --deposit-cents")
    add_rink.optional_int(
        "--puck-cents --sledge-cents --stick-pair-cents "
        "--helmet-cents --glove-cents --pad-cents "
        "--keeper-kit-cents",
    )
    book_rink.match_choices(
        sledge_hockey.FORMATS,
        sledge_hockey.DIVISIONS,
        format_default="six-a-side",
        division_default="open",
    )
    book_rink.optional("--coach --referee --linesman")
    book_rink.optional_int("--youngest-age --overtime-minutes --wind-knots")
    book_rink.flag("--penalty-shootout --ice-resurfaced")
    book_rink.optional_int(
        "--periods=3 --period-minutes=15 --goals-used=2 --pucks-used=1 --sledges-used",
        "--stick-pairs-used --helmets-used --gloves-used --pads-used",
        "--keeper-kits-used",
    )
    booking_leaves(actions, "sledge-hockey")
