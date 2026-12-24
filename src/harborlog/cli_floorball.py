"""Floorball rink bookings parser leaves."""

from __future__ import annotations

from harborlog import floorball
from harborlog.cli_common import Subparsers, sport_leaves


def add_floorball_commands(commands: Subparsers) -> None:
    actions, add_rink, book_rink = sport_leaves(commands, "floorball", "rink", dimensions=True)
    add_rink.choice("--kind", floorball.RINK_KINDS, default="full")
    add_rink.choice("--surface", floorball.SURFACES, default="synthetic")
    add_rink.optional_int("--ceiling-cm=800 --goals=2 --board-height-cm=50 --spectator-seats")
    add_rink.flag("--scoreboard --penalty-benches")
    add_rink.optional_int(
        "--balls-available --stick-sets --bib-sets --keeper-kits " "--eyewear-sets"
    )
    add_rink.optional_int(
        "--ball-cents --stick-cents --bib-cents --keeper-kit-cents " "--eyewear-cents"
    )
    book_rink.match_choices(
        floorball.FORMATS,
        floorball.DIVISIONS,
        format_default="six-a-side",
        division_default="mixed",
    )
    book_rink.optional("--coach --referee --second-referee")
    book_rink.optional_int("--youngest-age --extra-time-minutes")
    book_rink.choice("--ball-type", floorball.BALL_TYPES, default="standard")
    book_rink.optional_int("--periods=3 --period-minutes=20")
    book_rink.flag("--penalty-shootout")
    book_rink.optional_int(
        "--goals-used=2 --balls-used=1 --sticks-used --bibs-used --keeper-kits-used",
        "--eyewear-used",
    )
