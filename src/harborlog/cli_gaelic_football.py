"""Gaelic football pitch bookings parser leaves."""

from __future__ import annotations

from harborlog import gaelic_football
from harborlog.cli_common import Subparsers, sport_leaves


def add_gaelic_football_commands(commands: Subparsers) -> None:
    gaelic, add_pitch, book_pitch = sport_leaves(
        commands, "gaelic-football", "pitch", plural="pitches", dimensions=True
    )
    add_pitch.choice("--kind", gaelic_football.PITCH_KINDS, default="full")
    add_pitch.choice("--surface", gaelic_football.SURFACES, default="grass")
    add_pitch.optional_int("--goals=2 --changing-rooms --spectator-seats --dugouts")
    add_pitch.flag("--floodlit --scoreboard --goal-nets")
    add_pitch.optional_int(
        "--balls-available --bib-sets --glove-sets --mouthguards " "--boot-pairs"
    )
    add_pitch.optional_int(
        "--ball-cents --bib-cents --glove-cents --mouthguard-cents " "--boot-cents"
    )
    book_pitch.match_choices(
        gaelic_football.FORMATS,
        gaelic_football.DIVISIONS,
        format_default="15-a-side",
        division_default="mixed",
    )
    book_pitch.optional("--coach --referee --linesman --timekeeper")
    book_pitch.optional_int("--youngest-age --wind-knots --extra-time-minutes")
    book_pitch.choice("--ball-size", gaelic_football.BALL_SIZES, default="size-5")
    book_pitch.optional_int("--halves=2 --half-minutes=30")
    book_pitch.flag("--advanced-mark --sin-bin")
    book_pitch.optional_int(
        "--goals-used=2 --balls-used=1 --bibs-used --gloves-used --mouthguards-used", "--boots-used"
    )
