"""Ice dance rink bookings parser leaves."""

from __future__ import annotations

from moorwise import ice_dance
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_ice_dance_commands(commands: Subparsers) -> None:
    actions, add_rink, book_rink = sport_leaves(commands, "ice-dance", "rink", guests="dancers")
    add_rink.choice("--kind", ice_dance.RINK_KINDS, default="indoor")
    add_rink.choice("--rink-size", ice_dance.RINK_SIZES, default="championship")
    add_rink.choice("--surface", ice_dance.SURFACES, default="artificial-ice")
    add_rink.required_int("--capacity --length-cm --width-cm")
    add_rink.optional_int("--ceiling-cm --spectator-seats --changing-rooms", default=0)
    add_rink.flag(
        "--floodlit --scoreboard --sound-system --judges-stand --kiss-and-cry "
        "--boards --resurfacer"
    )
    add_rink.optional_int("--skate-pairs --costume-sets --glove-sets --helmet-sets", default=0)
    add_rink.required_int("--hourly-cents --deposit-cents")
    add_rink.optional_int("--skate-cents --costume-cents --glove-cents --helmet-cents", default=0)
    book_rink.choice("--format", ice_dance.FORMATS, default="free-dance")
    book_rink.choice("--purpose", ice_dance.PURPOSES, default="competition")
    book_rink.choice("--division", ice_dance.DIVISIONS, default="mixed")
    book_rink.level_choice()
    book_rink.optional("--coach --referee --technical-controller --technical-specialist")
    book_rink.optional_int("--youngest-age --wind-knots --lifts", default=0)
    book_rink.optional_int("--program-minutes", default=4)
    book_rink.optional_int("--performances", default=1)
    book_rink.flag("--music-declared --ice-resurfaced")
    book_rink.optional_int("--skates-used --costumes-used --gloves-used --helmets-used", default=0)
    booking_leaves(actions, "ice-dance")
