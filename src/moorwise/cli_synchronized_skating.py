"""Synchronized skating rink bookings parser leaves."""

from __future__ import annotations

from moorwise import synchronized_skating
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_synchronized_skating_commands(commands: Subparsers) -> None:
    actions, add_rink, book_rink = sport_leaves(
        commands, "synchronized-skating", "rink", guests="skaters"
    )
    add_rink.choice("--kind", synchronized_skating.RINK_KINDS, default="indoor")
    add_rink.choice("--rink-size", synchronized_skating.RINK_SIZES, default="championship")
    add_rink.choice("--surface", synchronized_skating.SURFACES, default="artificial-ice")
    add_rink.required_int("--capacity --length-cm --width-cm")
    add_rink.optional_int("--ceiling-cm --spectator-seats --changing-rooms", default=0)
    add_rink.flag("--floodlit --scoreboard --music-system --judges-stand --boards --resurfacer")
    add_rink.optional_int("--skate-pairs --costume-sets --glove-sets", default=0)
    add_rink.required_int("--hourly-cents --deposit-cents")
    add_rink.optional_int("--skate-cents --costume-cents --glove-cents", default=0)
    book_rink.choice("--format", synchronized_skating.FORMATS, default="free-skate")
    book_rink.choice("--purpose", synchronized_skating.PURPOSES, default="competition")
    book_rink.choice("--division", synchronized_skating.DIVISIONS, default="senior")
    book_rink.level_choice()
    book_rink.optional("--coach --referee --technical-controller --music-operator")
    book_rink.optional_int("--youngest-age --lifts --wind-knots", default=0)
    book_rink.optional_int("--elements", default=10)
    book_rink.optional_int("--program-minutes", default=4)
    book_rink.optional_int("--program-runs", default=1)
    book_rink.flag("--music-declared --ice-resurfaced")
    book_rink.optional_int("--skates-used --costumes-used --gloves-used", default=0)
    booking_leaves(actions, "synchronized-skating")
