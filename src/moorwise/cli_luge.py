"""Luge track bookings parser leaves.

The add-track leaf declares the track's refrigeration, size,
length, curves, drop and start ramps beside its start
handles, finish outrun, timing and scoreboard; the book leaf
declares the format, purpose, division and level, the coach
and officials, the runs and start ramp, prepared ice and
wind, and the sleds and kit the athletes hire."""

from __future__ import annotations

from moorwise import luge
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_luge_commands(commands: Subparsers) -> None:
    actions, add_track, book_track = sport_leaves(commands, "luge", "track", guests="athletes")
    add_track.choice("--kind", luge.TRACK_KINDS, default="refrigerated")
    add_track.choice("--track-size", luge.TRACK_SIZES, default="championship")
    add_track.required_int("--capacity --length-m --curves --drop-m")
    add_track.optional_int("--start-ramps=3 --spectator-seats --changing-rooms")
    add_track.flag("--floodlit --start-handles --finish-outrun --timing-system --scoreboard")
    add_track.optional_int("--sleds --helmet-sets --glove-sets --suit-sets --boot-sets")
    add_track.required_int("--hourly-cents --deposit-cents")
    add_track.optional_int("--sled-cents --helmet-cents --glove-cents --suit-cents --boot-cents")
    book_track.choice("--format", luge.FORMATS, default="singles")
    book_track.choice("--purpose", luge.PURPOSES, default="race")
    book_track.choice("--division", luge.DIVISIONS, default="men")
    book_track.level_choice()
    book_track.optional("--coach --referee --starter --technical-delegate")
    book_track.optional_int("--youngest-age --wind-knots")
    book_track.optional_int("--runs=2")
    book_track.choice("--start-position", luge.START_POSITIONS, default="mens")
    book_track.flag("--ice-prepared")
    book_track.optional_int("--sleds-used --helmets-used --gloves-used --suits-used --boots-used")
    booking_leaves(actions, "luge")
