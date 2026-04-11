"""Figure skating rink bookings parser leaves."""

from __future__ import annotations

from moorwise import figure_skating
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_figure_skating_commands(commands: Subparsers) -> None:
    actions, add_rink, book_rink = sport_leaves(
        commands, "figure-skating", "rink", guests="skaters"
    )
    add_rink.choice("--kind", figure_skating.RINK_KINDS, default="indoor")
    add_rink.choice("--rink-size", figure_skating.RINK_SIZES, default="championship")
    add_rink.choice("--surface", figure_skating.SURFACES, default="artificial-ice")
    add_rink.required_int("--capacity --length-cm --width-cm")
    add_rink.optional_int("--ceiling-cm --spectator-seats --changing-rooms", default=0)
    add_rink.flag("--floodlit --boards --scoreboard --music-system --judging-stand --resurfacer")
    add_rink.optional_int("--skate-pairs --helmet-sets --glove-sets --costume-sets", default=0)
    add_rink.required_int("--hourly-cents --deposit-cents")
    add_rink.optional_int("--skate-cents --helmet-cents --glove-cents --costume-cents", default=0)
    book_rink.choice("--format", figure_skating.FORMATS, default="singles")
    book_rink.choice("--purpose", figure_skating.PURPOSES, default="competition")
    book_rink.choice("--division", figure_skating.DIVISIONS, default="women")
    book_rink.level_choice()
    book_rink.optional("--coach --referee --judge --technical-specialist")
    book_rink.optional_int("--youngest-age --wind-knots", default=0)
    book_rink.choice("--segment", figure_skating.SEGMENTS, default="free-skate")
    book_rink.optional_int("--routines", default=1)
    book_rink.optional_int("--program-minutes", default=4)
    book_rink.flag("--ice-resurfaced --music-cleared")
    book_rink.optional_int("--skates-used --helmets-used --gloves-used --costumes-used", default=0)
    booking_leaves(actions, "figure-skating")
