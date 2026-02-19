"""Martial arts studio bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import Subparsers, booking_leaves, venue_leaves


def add_martial_arts_commands(commands: Subparsers) -> None:
    martial, add_studio, book_studio = venue_leaves(
        commands,
        "martial-arts",
        "martial arts studios",
        unit="studio",
        label="martial arts studio",
        guests="students",
    )
    add_studio.choice("--kind", ["tatami", "ring", "cage", "mixed"], default="mixed")
    add_studio.required_int("--capacity", "--mat-area-sqm", "--hourly-cents", "--deposit-cents")
    add_studio.optional_int("--heavy-bags", "--glove-pairs", "--shin-guard-sets", default=0)
    add_studio.flag("--allows-sparring")
    add_studio.optional_int("--glove-cents", "--shin-guard-cents", default=0)
    book_studio.choice(
        "--discipline",
        [
            "karate",
            "judo",
            "taekwondo",
            "boxing",
            "muay-thai",
            "jiu-jitsu",
            "aikido",
            "kung-fu",
            "mma",
        ],
        default="karate",
    )
    book_studio.level_choice()
    book_studio.optional("--instructor")
    book_studio.optional_int("--youngest-age", default=0)
    book_studio.flag("--sparring")
    book_studio.optional_int("--bags-used", "--gloves-used", "--shin-guards-used", default=0)
    booking_leaves(martial, "martial arts")
