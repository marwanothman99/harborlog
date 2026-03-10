"""Martial arts studio bookings parser leaves."""

from __future__ import annotations

from moorwise import martial_arts
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_martial_arts_commands(commands: Subparsers) -> None:
    martial, add_studio, book_studio = sport_leaves(
        commands,
        "martial-arts",
        "studio",
        guests="students",
    )
    add_studio.choice("--kind", martial_arts.STUDIO_KINDS, default="mixed")
    add_studio.required_int("--capacity", "--mat-area-sqm", "--hourly-cents", "--deposit-cents")
    add_studio.optional_int("--heavy-bags", "--glove-pairs", "--shin-guard-sets", default=0)
    add_studio.flag("--allows-sparring")
    add_studio.optional_int("--glove-cents", "--shin-guard-cents", default=0)
    book_studio.choice(
        "--discipline",
        martial_arts.DISCIPLINES,
        default="karate",
    )
    book_studio.level_choice()
    book_studio.optional("--instructor")
    book_studio.optional_int("--youngest-age", default=0)
    book_studio.flag("--sparring")
    book_studio.optional_int("--bags-used", "--gloves-used", "--shin-guards-used", default=0)
    booking_leaves(martial, "martial arts")
