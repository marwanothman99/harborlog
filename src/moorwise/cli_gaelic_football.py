"""Gaelic football pitch bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import Subparsers, booking_leaves, venue_leaves


def add_gaelic_football_commands(commands: Subparsers) -> None:
    gaelic, add_pitch, book_pitch = venue_leaves(
        commands,
        "gaelic-football",
        "gaelic football pitches",
        unit="pitch",
        plural="pitches",
        label="gaelic football pitch",
        plural_label="gaelic football pitches",
        guests="players",
    )
    add_pitch.choice("--kind", ["full", "reduced", "training"], default="full")
    add_pitch.choice("--surface", ["grass", "hybrid", "artificial"], default="grass")
    add_pitch.required_int("--capacity", "--length-cm", "--width-cm")
    add_pitch.optional_int("--goals", default=2)
    add_pitch.optional_int("--changing-rooms", "--spectator-seats", "--dugouts", default=0)
    add_pitch.flag("--floodlit", "--scoreboard", "--goal-nets")
    add_pitch.optional_int(
        "--balls-available",
        "--bib-sets",
        "--glove-sets",
        "--mouthguards",
        "--boot-pairs",
        default=0,
    )
    add_pitch.required_int("--hourly-cents", "--deposit-cents")
    add_pitch.optional_int(
        "--ball-cents",
        "--bib-cents",
        "--glove-cents",
        "--mouthguard-cents",
        "--boot-cents",
        default=0,
    )
    book_pitch.choice(
        "--format",
        ["15-a-side", "13-a-side", "11-a-side", "7-a-side"],
        default="15-a-side",
    )
    book_pitch.purpose_choice()
    book_pitch.choice("--division", ["men", "women", "mixed", "junior"], default="mixed")
    book_pitch.level_choice()
    book_pitch.optional("--coach", "--referee", "--linesman", "--timekeeper")
    book_pitch.optional_int("--youngest-age", "--wind-knots", "--extra-time-minutes", default=0)
    book_pitch.choice("--ball-size", ["size-3", "size-4", "size-5"], default="size-5")
    book_pitch.optional_int("--halves", default=2)
    book_pitch.optional_int("--half-minutes", default=30)
    book_pitch.flag("--advanced-mark", "--sin-bin")
    book_pitch.optional_int("--goals-used", default=2)
    book_pitch.optional_int("--balls-used", default=1)
    book_pitch.optional_int(
        "--bibs-used",
        "--gloves-used",
        "--mouthguards-used",
        "--boots-used",
        default=0,
    )
    booking_leaves(gaelic, "gaelic football")
