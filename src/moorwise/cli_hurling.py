"""Hurling pitch bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import Subparsers, booking_leaves, venue_leaves


def add_hurling_commands(commands: Subparsers) -> None:
    hurling, add_pitch, book_pitch = venue_leaves(
        commands,
        "hurling",
        "hurling pitches",
        unit="pitch",
        plural="pitches",
        label="hurling pitch",
        plural_label="hurling pitches",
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
        "--hurley-sets",
        "--helmet-sets",
        "--bib-sets",
        "--boot-pairs",
        default=0,
    )
    add_pitch.required_int("--hourly-cents", "--deposit-cents")
    add_pitch.optional_int(
        "--ball-cents",
        "--hurley-cents",
        "--helmet-cents",
        "--bib-cents",
        "--boot-cents",
        default=0,
    )
    book_pitch.choice(
        "--format",
        ["15-a-side", "13-a-side", "11-a-side", "7-a-side"],
        default="15-a-side",
    )
    book_pitch.purpose_choice()
    book_pitch.choice("--division", ["men", "camogie", "mixed", "junior"], default="mixed")
    book_pitch.level_choice()
    book_pitch.optional("--coach", "--referee", "--linesman", "--umpire", "--timekeeper")
    book_pitch.optional_int("--youngest-age", "--wind-knots", "--extra-time-minutes", default=0)
    book_pitch.choice(
        "--sliotar-type",
        ["first-touch", "quick-touch", "smart-touch", "size-4", "size-5"],
        default="size-5",
    )
    book_pitch.optional_int("--halves", default=2)
    book_pitch.optional_int("--half-minutes", default=30)
    book_pitch.flag("--sin-bin", "--penalty-competition")
    book_pitch.optional_int("--goals-used", default=2)
    book_pitch.optional_int("--balls-used", default=6)
    book_pitch.optional_int(
        "--hurleys-used",
        "--helmets-used",
        "--bibs-used",
        "--boots-used",
        default=0,
    )
    booking_leaves(hurling, "hurling")
