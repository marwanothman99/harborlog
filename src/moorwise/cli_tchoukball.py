"""Tchoukball court bookings parser leaves."""

from __future__ import annotations

from moorwise import tchoukball
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_tchoukball_commands(commands: Subparsers) -> None:
    actions, add_court, book_court = sport_leaves(commands, "tchoukball", "court")
    add_court.choice("--kind", tchoukball.COURT_KINDS, default="indoor")
    add_court.choice("--court-size", tchoukball.COURT_SIZES, default="full")
    add_court.choice(
        "--surface",
        tchoukball.SURFACES,
        default="synthetic",
    )
    add_court.required_int("--capacity --length-cm --width-cm")
    add_court.optional_int(
        "--ceiling-cm --spectator-seats --rebound-frames=2 --forbidden-zone-cm=300"
    )
    add_court.flag("--floodlit --scoreboard --landing-mats")
    add_court.optional_int("--balls-available --bib-sets --knee-pads --shoe-pairs")
    add_court.required_int("--hourly-cents --deposit-cents")
    add_court.optional_int("--ball-cents --bib-cents --knee-pad-cents --shoe-cents")
    book_court.match_choices(
        tchoukball.FORMATS,
        tchoukball.DIVISIONS,
        format_default="seven-a-side",
        division_default="mixed",
    )
    book_court.optional("--coach --referee --second-referee")
    book_court.optional_int("--youngest-age --wind-knots --extra-time-minutes")
    book_court.choice("--ball-size", tchoukball.BALL_SIZES, default="size-2")
    book_court.optional_int(
        "--periods=3 --period-minutes=15 --frames-used=2 --max-passes=3",
        "--balls-used=1 --bibs-used --knee-pads-used --shoes-used",
    )
    booking_leaves(actions, "tchoukball")
