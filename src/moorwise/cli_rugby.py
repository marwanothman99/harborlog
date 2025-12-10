"""Rugby pitch bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import (
    Subparsers,
    booking_leaves,
    choice,
    flag,
    level_choice,
    optional,
    optional_int,
    required_int,
    venue_group,
)


def add_rugby_commands(commands: Subparsers) -> None:
    rugby, add_pitch, book_pitch = venue_group(
        commands,
        "rugby",
        "rugby pitches",
        unit="pitch",
        plural="pitches",
        label="rugby pitch",
        plural_label="rugby pitches",
        guests="players",
    )
    choice(add_pitch, "--kind", ["union", "league", "sevens"], default="union")
    choice(add_pitch, "--surface", ["grass", "hybrid", "artificial"], default="grass")
    required_int(add_pitch, "--capacity", "--length-cm", "--width-cm")
    optional_int(add_pitch, "--posts", default=2)
    optional_int(add_pitch, "--changing-rooms", "--spectator-seats", default=0)
    flag(add_pitch, "--floodlit", "--scoreboard", "--padded-posts")
    optional_int(
        add_pitch,
        "--balls-available",
        "--bib-sets",
        "--headguards",
        "--mouthguards",
        "--boot-pairs",
        default=0,
    )
    required_int(add_pitch, "--hourly-cents", "--deposit-cents")
    optional_int(
        add_pitch,
        "--ball-cents",
        "--bib-cents",
        "--headguard-cents",
        "--mouthguard-cents",
        "--boot-cents",
        default=0,
    )
    choice(book_pitch, "--format", ["15s", "13s", "10s", "7s", "touch"], default="15s")
    choice(
        book_pitch,
        "--purpose",
        ["match", "practice", "coaching", "tournament"],
        default="match",
    )
    choice(book_pitch, "--division", ["men", "women", "mixed", "junior"], default="mixed")
    level_choice(book_pitch)
    optional(book_pitch, "--coach", "--referee", "--touch-judge")
    optional_int(book_pitch, "--youngest-age", "--wind-knots", default=0)
    choice(book_pitch, "--ball-size", ["size-3", "size-4", "size-5"], default="size-5")
    optional_int(book_pitch, "--halves", default=2)
    optional_int(book_pitch, "--half-minutes", default=40)
    choice(
        book_pitch,
        "--scrums",
        ["contested", "uncontested", "none"],
        default="contested",
    )
    flag(book_pitch, "--lineouts-used")
    optional_int(book_pitch, "--posts-used", default=2)
    optional_int(book_pitch, "--balls-used", default=1)
    optional_int(
        book_pitch,
        "--bibs-used",
        "--headguards-used",
        "--mouthguards-used",
        "--boots-used",
        default=0,
    )
    booking_leaves(rugby, "rugby")
