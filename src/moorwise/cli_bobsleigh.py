"""Bobsleigh track bookings parser leaves.

The add-track leaf declares the track's refrigeration, size,
length, curves, drop and start houses beside its braking
straight, timing and scoreboard; the book leaf declares the
crew format, purpose, division and level, the coach and
officials, the runs and start position, prepared ice and
wind, and the sleds and kit the crews hire."""

from __future__ import annotations

from moorwise import bobsleigh
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_bobsleigh_commands(commands: Subparsers) -> None:
    actions, add_track, book_track = sport_leaves(commands, "bobsleigh", "track", guests="athletes")
    add_track.choice("--kind", bobsleigh.TRACK_KINDS, default="refrigerated")
    add_track.choice("--track-size", bobsleigh.TRACK_SIZES, default="championship")
    add_track.required_int("--capacity --length-m --curves --drop-m")
    add_track.optional_int("--start-houses=2 --spectator-seats --changing-rooms")
    add_track.flag("--floodlit --braking-straight --timing-system --scoreboard")
    add_track.optional_int("--sleds --helmet-sets --glove-sets --suit-sets --spike-shoe-pairs")
    add_track.required_int("--hourly-cents --deposit-cents")
    add_track.optional_int(
        "--sled-cents --helmet-cents --glove-cents --suit-cents --spike-shoe-cents"
    )
    book_track.choice("--format", bobsleigh.FORMATS, default="four-man")
    book_track.choice("--purpose", bobsleigh.PURPOSES, default="race")
    book_track.choice("--division", bobsleigh.DIVISIONS, default="men")
    book_track.level_choice()
    book_track.optional("--coach --referee --starter --jury-president")
    book_track.optional_int("--youngest-age --wind-knots")
    book_track.optional_int("--runs=2")
    book_track.choice("--start-position", bobsleigh.START_POSITIONS, default="top")
    book_track.flag("--ice-prepared")
    book_track.optional_int("--sleds-used --helmets-used --gloves-used --suits-used")
    book_track.optional_int("--spike-shoes-used")
    booking_leaves(actions, "bobsleigh")
