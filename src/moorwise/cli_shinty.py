"""Shinty pitch bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import Subparsers, booking_leaves, venue_leaves


def add_shinty_commands(commands: Subparsers) -> None:
    shinty, add_pitch, book_pitch = venue_leaves(
        commands,
        "shinty",
        "shinty pitches",
        unit="pitch",
        plural="pitches",
        label="shinty pitch",
        plural_label="shinty pitches",
        guests="players",
    )
    add_pitch.choice("--kind", ["full", "training", "indoor"], default="full")
    add_pitch.choice(
        "--surface",
        ["grass", "hybrid", "artificial", "synthetic", "sport-court"],
        default="grass",
    )
    add_pitch.required_int("--capacity", "--length-cm", "--width-cm")
    add_pitch.optional_int("--ceiling-cm", "--spectator-seats", "--changing-rooms", default=0)
    add_pitch.optional_int("--goals", default=2)
    add_pitch.flag("--floodlit", "--scoreboard", "--goal-nets", "--boards")
    add_pitch.optional_int(
        "--balls-available",
        "--caman-sets",
        "--helmet-sets",
        "--bib-sets",
        "--boot-pairs",
        "--keeper-kits",
        default=0,
    )
    add_pitch.required_int("--hourly-cents", "--deposit-cents")
    add_pitch.optional_int(
        "--ball-cents",
        "--caman-cents",
        "--helmet-cents",
        "--bib-cents",
        "--boot-cents",
        "--keeper-kit-cents",
        default=0,
    )
    book_pitch.choice(
        "--format",
        ["twelve-a-side", "six-a-side", "skills-practice"],
        default="twelve-a-side",
    )
    book_pitch.purpose_choice()
    book_pitch.choice("--division", ["men", "women", "mixed", "junior"], default="men")
    book_pitch.level_choice()
    book_pitch.optional("--coach", "--referee", "--goal-judge")
    book_pitch.optional_int("--youngest-age", "--extra-time-minutes", "--wind-knots", default=0)
    book_pitch.optional_int("--halves", default=2)
    book_pitch.optional_int("--half-minutes", default=45)
    book_pitch.optional_int("--goals-used", default=2)
    book_pitch.optional_int("--balls-used", default=1)
    book_pitch.optional_int(
        "--camans-used",
        "--helmets-used",
        "--bibs-used",
        "--boots-used",
        "--keeper-kits-used",
        default=0,
    )
    booking_leaves(shinty, "shinty")
