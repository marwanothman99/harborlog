"""Futsal court bookings parser leaves."""

from __future__ import annotations

from moorwise import futsal
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_futsal_commands(commands: Subparsers) -> None:
    actions, add_court, book_court = sport_leaves(commands, "futsal", "court")
    add_court.choice("--kind", futsal.COURT_KINDS, default="indoor")
    add_court.choice(
        "--court-size",
        futsal.COURT_SIZES,
        default="standard",
    )
    add_court.choice(
        "--surface",
        futsal.SURFACES,
        default="synthetic",
    )
    add_court.required_int("--capacity --length-cm --width-cm")
    add_court.optional_int("--ceiling-cm --spectator-seats --goals=2")
    add_court.flag("--floodlit --scoreboard --foul-board")
    add_court.optional_int("--balls-available --bib-sets --shoe-pairs --glove-pairs")
    add_court.required_int("--hourly-cents --deposit-cents")
    add_court.optional_int("--ball-cents --bib-cents --shoe-cents --glove-cents")
    book_court.match_choices(
        futsal.FORMATS, futsal.DIVISIONS, format_default="5v5", division_default="mixed"
    )
    book_court.optional("--coach --referee --second-referee")
    book_court.optional_int("--youngest-age --wind-knots")
    book_court.choice("--ball-size", futsal.BALL_SIZES, default="standard")
    book_court.optional_int(
        "--halves=2 --half-minutes=20 --goals-used=2 --foul-limit=5",
        "--extra-time-minutes --balls-used=1 --bibs-used --shoes-used --gloves-used",
    )
    booking_leaves(actions, "futsal")
