"""Netball court bookings parser leaves."""

from __future__ import annotations

from harborlog import netball
from harborlog.cli_common import Subparsers, sport_leaves


def add_netball_commands(commands: Subparsers) -> None:
    actions, add_court, book_court = sport_leaves(commands, "netball", "court", dimensions=True)
    add_court.choice("--kind", netball.COURT_KINDS, default="indoor")
    add_court.choice("--court-size", netball.COURT_SIZES, default="full")
    add_court.choice(
        "--surface",
        netball.SURFACES,
        default="synthetic",
    )
    add_court.optional_int("--ceiling-cm --spectator-seats --goal-posts=2 --ring-height-cm=305")
    add_court.flag("--floodlit --scoreboard --post-padding")
    add_court.optional_int("--balls-available --bib-sets --shoe-pairs")
    add_court.optional_int("--ball-cents --bib-cents --shoe-cents")
    book_court.match_choices(
        netball.FORMATS, netball.DIVISIONS, format_default="seven-a-side", division_default="women"
    )
    book_court.optional("--coach --umpire --second-umpire")
    book_court.optional_int("--youngest-age --wind-knots --extra-time-minutes")
    book_court.choice("--ball-size", netball.BALL_SIZES, default="size-5")
    book_court.optional_int(
        "--quarters=4 --quarter-minutes=15 --goals-used=2 --balls-used=1 --bibs-used",
        "--shoes-used",
    )
