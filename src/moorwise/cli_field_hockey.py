"""Field hockey pitch bookings parser leaves."""

from __future__ import annotations

from moorwise import field_hockey
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_field_hockey_commands(commands: Subparsers) -> None:
    hockey, add_pitch, book_pitch = sport_leaves(
        commands,
        "field-hockey",
        "pitch",
        plural="pitches",
    )
    add_pitch.choice("--kind", field_hockey.PITCH_KINDS, default="outdoor")
    add_pitch.choice("--pitch-size", field_hockey.PITCH_SIZES, default="full")
    add_pitch.choice(
        "--surface",
        field_hockey.SURFACES,
        default="water-based",
    )
    add_pitch.required_int("--capacity --length-cm --width-cm")
    add_pitch.optional_int("--ceiling-cm --spectator-seats --dugouts --goals=2")
    add_pitch.flag("--floodlit --scoreboard --video-umpire --watering-system")
    add_pitch.optional_int(
        "--balls-available --stick-sets --shin-guard-sets " "--bib-sets --keeper-kits"
    )
    add_pitch.required_int("--hourly-cents --deposit-cents")
    add_pitch.optional_int(
        "--ball-cents --stick-cents --shin-guard-cents --bib-cents " "--keeper-kit-cents"
    )
    book_pitch.match_choices(
        field_hockey.FORMATS,
        field_hockey.DIVISIONS,
        format_default="11v11",
        division_default="mixed",
    )
    book_pitch.optional("--coach --umpire --second-umpire")
    book_pitch.optional_int(
        "--youngest-age --wind-knots --quarters=4 --quarter-minutes=15 --goals-used=2",
        "--extra-time-minutes",
    )
    book_pitch.flag("--pitch-watered")
    book_pitch.optional_int(
        "--balls-used=1 --sticks-used --shin-guards-used --bibs-used", "--keeper-kits-used"
    )
    booking_leaves(hockey, "field hockey")
