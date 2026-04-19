"""Short track rink bookings parser leaves."""

from __future__ import annotations

from moorwise import short_track
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_short_track_commands(commands: Subparsers) -> None:
    actions, add_rink, book_rink = sport_leaves(commands, "short-track", "rink", guests="skaters")
    add_rink.choice("--kind", short_track.RINK_KINDS, default="indoor")
    add_rink.choice("--rink-size", short_track.RINK_SIZES, default="championship")
    add_rink.choice("--surface", short_track.SURFACES, default="artificial-ice")
    add_rink.required_int("--capacity --length-cm --width-cm")
    add_rink.optional_int("--ceiling-cm --spectator-seats --changing-rooms", default=0)
    add_rink.optional_int("--track-m", default=111)
    add_rink.flag(
        "--floodlit --scoreboard --timing-system --photo-finish --safety-mats --resurfacer"
    )
    add_rink.optional_int(
        "--skate-pairs --helmet-sets --glove-sets --suit-sets --neck-guard-sets --timing-chips",
        default=0,
    )
    add_rink.required_int("--hourly-cents --deposit-cents")
    add_rink.optional_int(
        "--skate-cents --helmet-cents --glove-cents --suit-cents --neck-guard-cents --chip-cents",
        default=0,
    )
    book_rink.choice("--format", short_track.FORMATS, default="individual")
    book_rink.choice("--purpose", short_track.PURPOSES, default="race")
    book_rink.choice("--division", short_track.DIVISIONS, default="men")
    book_rink.level_choice()
    book_rink.optional("--coach --referee --starter --timekeeper")
    book_rink.optional_int("--youngest-age --wind-knots", default=0)
    book_rink.optional_int("--distance-m", default=1000)
    book_rink.optional_int("--heats", default=1)
    book_rink.flag("--ice-resurfaced")
    book_rink.optional_int(
        "--skates-used --helmets-used --gloves-used --suits-used --neck-guards-used --chips-used",
        default=0,
    )
    booking_leaves(actions, "short-track")
