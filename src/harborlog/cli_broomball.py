"""Broomball rink bookings parser leaves."""

from __future__ import annotations

from harborlog import broomball
from harborlog.cli_common import Subparsers, sport_leaves


def add_broomball_commands(commands: Subparsers) -> None:
    actions, add_rink, book_rink = sport_leaves(commands, "broomball", "rink", dimensions=True)
    add_rink.choice("--kind", broomball.RINK_KINDS, default="indoor")
    add_rink.choice("--rink-size", broomball.RINK_SIZES, default="full")
    add_rink.choice("--surface", broomball.SURFACES, default="artificial-ice")
    add_rink.optional_int("--ceiling-cm --goals=2 --spectator-seats --changing-rooms")
    add_rink.flag("--floodlit --scoreboard --goal-nets --boards --penalty-box --resurfacer")
    add_rink.optional_int(
        "--balls-available --broom-sets --shoe-pairs --helmet-sets " "--bib-sets --keeper-kits",
    )
    add_rink.optional_int(
        "--ball-cents --broom-cents --shoe-cents --helmet-cents " "--bib-cents --keeper-kit-cents",
    )
    book_rink.match_choices(
        broomball.FORMATS,
        broomball.DIVISIONS,
        format_default="six-a-side",
        division_default="mixed",
    )
    book_rink.optional("--coach --referee --second-referee")
    book_rink.optional_int(
        "--youngest-age --extra-time-minutes --wind-knots --halves=2", "--half-minutes=18"
    )
    book_rink.flag("--penalty-shootout --ice-resurfaced")
    book_rink.optional_int(
        "--goals-used=2 --balls-used=1 --brooms-used --shoes-used --helmets-used",
        "--bibs-used --keeper-kits-used",
    )
