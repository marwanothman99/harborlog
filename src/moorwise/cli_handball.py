"""Handball court bookings parser leaves."""

from __future__ import annotations

from moorwise import handball
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_handball_commands(commands: Subparsers) -> None:
    actions, add_court, book_court = sport_leaves(commands, "handball", "court")
    add_court.choice("--kind", handball.COURT_KINDS, default="indoor")
    add_court.choice("--court-size", handball.COURT_SIZES, default="full")
    add_court.choice(
        "--surface",
        handball.SURFACES,
        default="synthetic",
    )
    add_court.required_int("--capacity --length-cm")
    add_court.optional_int("--ceiling-cm --spectator-seats --goals=2")
    add_court.flag("--floodlit --scoreboard --suspension-clock --resin-allowed")
    add_court.optional_int("--balls-available --bib-sets --shoe-pairs --glove-pairs")
    add_court.required_int("--hourly-cents --deposit-cents")
    add_court.optional_int("--ball-cents --bib-cents --shoe-cents --glove-cents")
    book_court.choice(
        "--format",
        handball.FORMATS,
        default="7v7",
    )
    book_court.purpose_choice()
    book_court.level_choice()
    book_court.optional("--coach --referee --timekeeper")
    book_court.optional_int("--youngest-age --wind-knots")
    book_court.choice(
        "--ball-size",
        handball.BALL_SIZES,
        default="size-3",
    )
    book_court.optional_int("--periods=2 --period-minutes=30 --goals-used=2")
    book_court.choice(
        "--defense",
        handball.DEFENSES,
        default="6-0",
    )
    book_court.flag("--resin-used")
    book_court.optional_int("--balls-used=1 --bibs-used --shoes-used --gloves-used")
    booking_leaves(actions, "handball")
