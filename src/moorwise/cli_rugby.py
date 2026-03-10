"""Rugby pitch bookings parser leaves."""

from __future__ import annotations

from moorwise import rugby
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_rugby_commands(commands: Subparsers) -> None:
    actions, add_pitch, book_pitch = sport_leaves(commands, "rugby", "pitch", plural="pitches")
    add_pitch.choice("--kind", rugby.PITCH_KINDS, default="union")
    add_pitch.choice("--surface", rugby.SURFACES, default="grass")
    add_pitch.required_int("--capacity", "--length-cm", "--width-cm")
    add_pitch.optional_int("--posts", default=2)
    add_pitch.optional_int("--changing-rooms", "--spectator-seats", default=0)
    add_pitch.flag("--floodlit", "--scoreboard", "--padded-posts")
    add_pitch.optional_int(
        "--balls-available",
        "--bib-sets",
        "--headguards",
        "--mouthguards",
        "--boot-pairs",
        default=0,
    )
    add_pitch.required_int("--hourly-cents", "--deposit-cents")
    add_pitch.optional_int(
        "--ball-cents",
        "--bib-cents",
        "--headguard-cents",
        "--mouthguard-cents",
        "--boot-cents",
        default=0,
    )
    book_pitch.choice("--format", rugby.FORMATS, default="15s")
    book_pitch.purpose_choice()
    book_pitch.choice("--division", rugby.DIVISIONS, default="mixed")
    book_pitch.level_choice()
    book_pitch.optional("--coach", "--referee", "--touch-judge")
    book_pitch.optional_int("--youngest-age", "--wind-knots", default=0)
    book_pitch.choice("--ball-size", rugby.BALL_SIZES, default="size-5")
    book_pitch.optional_int("--halves", default=2)
    book_pitch.optional_int("--half-minutes", default=40)
    book_pitch.choice(
        "--scrums",
        rugby.SCRUMS,
        default="contested",
    )
    book_pitch.flag("--lineouts-used")
    book_pitch.optional_int("--posts-used", default=2)
    book_pitch.optional_int("--balls-used", default=1)
    book_pitch.optional_int(
        "--bibs-used",
        "--headguards-used",
        "--mouthguards-used",
        "--boots-used",
        default=0,
    )
    booking_leaves(actions, "rugby")
