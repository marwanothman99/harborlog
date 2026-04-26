"""Shinty pitch bookings parser leaves."""

from __future__ import annotations

from moorwise import shinty
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_shinty_commands(commands: Subparsers) -> None:
    actions, add_pitch, book_pitch = sport_leaves(commands, "shinty", "pitch", plural="pitches")
    add_pitch.choice("--kind", shinty.PITCH_KINDS, default="full")
    add_pitch.choice(
        "--surface",
        shinty.SURFACES,
        default="grass",
    )
    add_pitch.required_int("--capacity --length-cm --width-cm")
    add_pitch.optional_int("--ceiling-cm --spectator-seats --changing-rooms --goals=2")
    add_pitch.flag("--floodlit --scoreboard --goal-nets --boards")
    add_pitch.optional_int(
        "--balls-available --caman-sets --helmet-sets --bib-sets " "--boot-pairs --keeper-kits",
    )
    add_pitch.required_int("--hourly-cents --deposit-cents")
    add_pitch.optional_int(
        "--ball-cents --caman-cents --helmet-cents --bib-cents " "--boot-cents --keeper-kit-cents",
    )
    book_pitch.match_choices(
        shinty.FORMATS, shinty.DIVISIONS, format_default="twelve-a-side", division_default="men"
    )
    book_pitch.optional("--coach --referee --goal-judge")
    book_pitch.optional_int(
        "--youngest-age --extra-time-minutes --wind-knots --halves=2",
        "--half-minutes=45 --goals-used=2 --balls-used=1 --camans-used --helmets-used",
        "--bibs-used --boots-used --keeper-kits-used",
    )
    booking_leaves(actions, "shinty")
