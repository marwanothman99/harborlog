"""Field hockey pitch bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import Subparsers, booking_leaves, venue_leaves


def add_field_hockey_commands(commands: Subparsers) -> None:
    hockey, add_pitch, book_pitch = venue_leaves(
        commands,
        "field-hockey",
        "field hockey pitches",
        unit="pitch",
        label="field hockey pitch",
        guests="players",
        plural="pitches",
        plural_label="field hockey pitches",
    )
    add_pitch.choice("--kind", ["outdoor", "indoor"], default="outdoor")
    add_pitch.choice("--pitch-size", ["full", "half", "training"], default="full")
    add_pitch.choice(
        "--surface",
        ["water-based", "sand-dressed", "hybrid", "synthetic"],
        default="water-based",
    )
    add_pitch.required_int("--capacity", "--length-cm", "--width-cm")
    add_pitch.optional_int("--ceiling-cm", "--spectator-seats", "--dugouts", default=0)
    add_pitch.optional_int("--goals", default=2)
    add_pitch.flag("--floodlit", "--scoreboard", "--video-umpire", "--watering-system")
    add_pitch.optional_int(
        "--balls-available",
        "--stick-sets",
        "--shin-guard-sets",
        "--bib-sets",
        "--keeper-kits",
        default=0,
    )
    add_pitch.required_int("--hourly-cents", "--deposit-cents")
    add_pitch.optional_int(
        "--ball-cents",
        "--stick-cents",
        "--shin-guard-cents",
        "--bib-cents",
        "--keeper-kit-cents",
        default=0,
    )
    book_pitch.choice(
        "--format",
        ["11v11", "7v7", "5v5", "goalkeeper-practice"],
        default="11v11",
    )
    book_pitch.purpose_choice()
    book_pitch.choice(
        "--division",
        ["men", "women", "mixed", "junior", "masters"],
        default="mixed",
    )
    book_pitch.level_choice()
    book_pitch.optional("--coach", "--umpire", "--second-umpire")
    book_pitch.optional_int("--youngest-age", "--wind-knots", default=0)
    book_pitch.optional_int("--quarters", default=4)
    book_pitch.optional_int("--quarter-minutes", default=15)
    book_pitch.optional_int("--goals-used", default=2)
    book_pitch.optional_int("--extra-time-minutes", default=0)
    book_pitch.flag("--pitch-watered")
    book_pitch.optional_int("--balls-used", default=1)
    book_pitch.optional_int(
        "--sticks-used",
        "--shin-guards-used",
        "--bibs-used",
        "--keeper-kits-used",
        default=0,
    )
    booking_leaves(hockey, "field hockey")
