"""Rugby pitch bookings parser leaves."""

from __future__ import annotations

from moorwise import rugby
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_rugby_commands(commands: Subparsers) -> None:
    actions, add_pitch, book_pitch = sport_leaves(commands, "rugby", "pitch", plural="pitches")
    add_pitch.choice("--kind", rugby.PITCH_KINDS, default="union")
    add_pitch.choice("--surface", rugby.SURFACES, default="grass")
    add_pitch.required_int("--capacity --length-cm --width-cm")
    add_pitch.optional_int("--posts=2 --changing-rooms --spectator-seats")
    add_pitch.flag("--floodlit --scoreboard --padded-posts")
    add_pitch.optional_int(
        "--balls-available --bib-sets --headguards --mouthguards " "--boot-pairs"
    )
    add_pitch.required_int("--hourly-cents --deposit-cents")
    add_pitch.optional_int(
        "--ball-cents --bib-cents --headguard-cents " "--mouthguard-cents --boot-cents"
    )
    book_pitch.match_choices(
        rugby.FORMATS, rugby.DIVISIONS, format_default="15s", division_default="mixed"
    )
    book_pitch.optional("--coach --referee --touch-judge")
    book_pitch.optional_int("--youngest-age --wind-knots")
    book_pitch.choice("--ball-size", rugby.BALL_SIZES, default="size-5")
    book_pitch.optional_int("--halves=2 --half-minutes=40")
    book_pitch.choice(
        "--scrums",
        rugby.SCRUMS,
        default="contested",
    )
    book_pitch.flag("--lineouts-used")
    book_pitch.optional_int(
        "--posts-used=2 --balls-used=1 --bibs-used --headguards-used",
        "--mouthguards-used --boots-used",
    )
    booking_leaves(actions, "rugby")
