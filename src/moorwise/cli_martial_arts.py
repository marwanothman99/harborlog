"""Martial arts studio bookings parser leaves."""

from __future__ import annotations

import argparse

from moorwise.cli_common import (
    booking_leaves,
    choice,
    flag,
    level_choice,
    optional,
    optional_int,
    required_int,
    venue_group,
)


def add_martial_arts_commands(
    commands: argparse._SubParsersAction,  # type: ignore[type-arg]
) -> None:
    martial, add_studio, book_studio = venue_group(
        commands,
        "martial-arts",
        "martial arts studios",
        unit="studio",
        label="martial arts studio",
        guests="students",
        list_filters=("--status", "--kind"),
    )
    choice(add_studio, "--kind", ["tatami", "ring", "cage", "mixed"], default="mixed")
    required_int(add_studio, "--capacity", "--mat-area-sqm")
    required_int(add_studio, "--hourly-cents", "--deposit-cents")
    optional_int(add_studio, "--heavy-bags", "--glove-pairs", "--shin-guard-sets", default=0)
    flag(add_studio, "--allows-sparring")
    optional_int(add_studio, "--glove-cents", "--shin-guard-cents", default=0)
    choice(
        book_studio,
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
    level_choice(book_studio)
    optional(book_studio, "--instructor")
    optional_int(book_studio, "--youngest-age", default=0)
    flag(book_studio, "--sparring")
    optional_int(book_studio, "--bags-used", "--gloves-used", "--shin-guards-used", default=0)
    booking_leaves(martial, "martial arts")
