"""Gaelic football pitch bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import (
    Subparsers,
    booking_leaves,
    choice,
    flag,
    level_choice,
    optional,
    optional_int,
    purpose_choice,
    required_int,
    venue_group,
)


def add_gaelic_football_commands(commands: Subparsers) -> None:
    gaelic, add_pitch, book_pitch = venue_group(
        commands,
        "gaelic-football",
        "gaelic football pitches",
        unit="pitch",
        plural="pitches",
        label="gaelic football pitch",
        plural_label="gaelic football pitches",
        guests="players",
    )
    choice(add_pitch, "--kind", ["full", "reduced", "training"], default="full")
    choice(add_pitch, "--surface", ["grass", "hybrid", "artificial"], default="grass")
    required_int(add_pitch, "--capacity", "--length-cm", "--width-cm")
    optional_int(add_pitch, "--goals", default=2)
    optional_int(add_pitch, "--changing-rooms", "--spectator-seats", "--dugouts", default=0)
    flag(add_pitch, "--floodlit", "--scoreboard", "--goal-nets")
    optional_int(
        add_pitch,
        "--balls-available",
        "--bib-sets",
        "--glove-sets",
        "--mouthguards",
        "--boot-pairs",
        default=0,
    )
    required_int(add_pitch, "--hourly-cents", "--deposit-cents")
    optional_int(
        add_pitch,
        "--ball-cents",
        "--bib-cents",
        "--glove-cents",
        "--mouthguard-cents",
        "--boot-cents",
        default=0,
    )
    choice(
        book_pitch,
        "--format",
        ["15-a-side", "13-a-side", "11-a-side", "7-a-side"],
        default="15-a-side",
    )
    purpose_choice(book_pitch)
    choice(book_pitch, "--division", ["men", "women", "mixed", "junior"], default="mixed")
    level_choice(book_pitch)
    optional(book_pitch, "--coach", "--referee", "--linesman", "--timekeeper")
    optional_int(book_pitch, "--youngest-age", "--wind-knots", "--extra-time-minutes", default=0)
    choice(book_pitch, "--ball-size", ["size-3", "size-4", "size-5"], default="size-5")
    optional_int(book_pitch, "--halves", default=2)
    optional_int(book_pitch, "--half-minutes", default=30)
    flag(book_pitch, "--advanced-mark", "--sin-bin")
    optional_int(book_pitch, "--goals-used", default=2)
    optional_int(book_pitch, "--balls-used", default=1)
    optional_int(
        book_pitch,
        "--bibs-used",
        "--gloves-used",
        "--mouthguards-used",
        "--boots-used",
        default=0,
    )
    booking_leaves(gaelic, "gaelic football")
