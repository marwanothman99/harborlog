"""Hurling pitch bookings parser leaves."""

from __future__ import annotations

from moorwise import hurling
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_hurling_commands(commands: Subparsers) -> None:
    actions, add_pitch, book_pitch = sport_leaves(commands, "hurling", "pitch", plural="pitches")
    add_pitch.choice("--kind", hurling.PITCH_KINDS, default="full")
    add_pitch.choice("--surface", hurling.SURFACES, default="grass")
    add_pitch.required_int("--capacity --length-cm --width-cm")
    add_pitch.optional_int("--goals=2 --changing-rooms --spectator-seats --dugouts")
    add_pitch.flag("--floodlit --scoreboard --goal-nets")
    add_pitch.optional_int(
        "--balls-available --hurley-sets --helmet-sets --bib-sets " "--boot-pairs"
    )
    add_pitch.required_int("--hourly-cents --deposit-cents")
    add_pitch.optional_int("--ball-cents --hurley-cents --helmet-cents --bib-cents " "--boot-cents")
    book_pitch.match_choices(
        hurling.FORMATS, hurling.DIVISIONS, format_default="15-a-side", division_default="mixed"
    )
    book_pitch.optional("--coach --referee --linesman --umpire --timekeeper")
    book_pitch.optional_int("--youngest-age --wind-knots --extra-time-minutes")
    book_pitch.choice(
        "--sliotar-type",
        hurling.SLIOTAR_TYPES,
        default="size-5",
    )
    book_pitch.optional_int("--halves=2 --half-minutes=30")
    book_pitch.flag("--sin-bin --penalty-competition")
    book_pitch.optional_int(
        "--goals-used=2 --balls-used=6 --hurleys-used --helmets-used --bibs-used", "--boots-used"
    )
    booking_leaves(actions, "hurling")
