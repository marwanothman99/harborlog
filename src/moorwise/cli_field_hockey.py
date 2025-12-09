"""Field hockey pitch bookings parser leaves."""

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


def add_field_hockey_commands(commands: Subparsers) -> None:
    hockey, add_pitch, book_pitch = venue_group(
        commands,
        "field-hockey",
        "field hockey pitches",
        unit="pitch",
        label="field hockey pitch",
        guests="players",
        plural="pitches",
        plural_label="field hockey pitches",
    )
    choice(add_pitch, "--kind", ["outdoor", "indoor"], default="outdoor")
    choice(add_pitch, "--pitch-size", ["full", "half", "training"], default="full")
    choice(
        add_pitch,
        "--surface",
        ["water-based", "sand-dressed", "hybrid", "synthetic"],
        default="water-based",
    )
    required_int(add_pitch, "--capacity", "--length-cm", "--width-cm")
    optional_int(add_pitch, "--ceiling-cm", "--spectator-seats", "--dugouts", default=0)
    optional_int(add_pitch, "--goals", default=2)
    flag(add_pitch, "--floodlit", "--scoreboard", "--video-umpire", "--watering-system")
    optional_int(
        add_pitch,
        "--balls-available",
        "--stick-sets",
        "--shin-guard-sets",
        "--bib-sets",
        "--keeper-kits",
        default=0,
    )
    required_int(add_pitch, "--hourly-cents", "--deposit-cents")
    optional_int(
        add_pitch,
        "--ball-cents",
        "--stick-cents",
        "--shin-guard-cents",
        "--bib-cents",
        "--keeper-kit-cents",
        default=0,
    )
    choice(
        book_pitch,
        "--format",
        ["11v11", "7v7", "5v5", "goalkeeper-practice"],
        default="11v11",
    )
    choice(
        book_pitch,
        "--purpose",
        ["match", "practice", "coaching", "tournament"],
        default="match",
    )
    choice(
        book_pitch,
        "--division",
        ["men", "women", "mixed", "junior", "masters"],
        default="mixed",
    )
    level_choice(book_pitch)
    optional(book_pitch, "--coach", "--umpire", "--second-umpire")
    optional_int(book_pitch, "--youngest-age", "--wind-knots", default=0)
    optional_int(book_pitch, "--quarters", default=4)
    optional_int(book_pitch, "--quarter-minutes", default=15)
    optional_int(book_pitch, "--goals-used", default=2)
    optional_int(book_pitch, "--extra-time-minutes", default=0)
    flag(book_pitch, "--pitch-watered")
    optional_int(book_pitch, "--balls-used", default=1)
    optional_int(
        book_pitch,
        "--sticks-used",
        "--shin-guards-used",
        "--bibs-used",
        "--keeper-kits-used",
        default=0,
    )
    booking_leaves(hockey, "field hockey")
