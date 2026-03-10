"""Netball court bookings parser leaves."""

from __future__ import annotations

from moorwise import netball
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_netball_commands(commands: Subparsers) -> None:
    actions, add_court, book_court = sport_leaves(commands, "netball", "court")
    add_court.choice("--kind", netball.COURT_KINDS, default="indoor")
    add_court.choice("--court-size", netball.COURT_SIZES, default="full")
    add_court.choice(
        "--surface",
        netball.SURFACES,
        default="synthetic",
    )
    add_court.required_int("--capacity", "--length-cm", "--width-cm")
    add_court.optional_int("--ceiling-cm", "--spectator-seats", default=0)
    add_court.optional_int("--goal-posts", default=2)
    add_court.optional_int("--ring-height-cm", default=305)
    add_court.flag("--floodlit", "--scoreboard", "--post-padding")
    add_court.optional_int("--balls-available", "--bib-sets", "--shoe-pairs", default=0)
    add_court.required_int("--hourly-cents", "--deposit-cents")
    add_court.optional_int("--ball-cents", "--bib-cents", "--shoe-cents", default=0)
    book_court.choice(
        "--format",
        netball.FORMATS,
        default="seven-a-side",
    )
    book_court.purpose_choice()
    book_court.choice("--division", netball.DIVISIONS, default="women")
    book_court.level_choice()
    book_court.optional("--coach", "--umpire", "--second-umpire")
    book_court.optional_int("--youngest-age", "--wind-knots", "--extra-time-minutes", default=0)
    book_court.choice("--ball-size", netball.BALL_SIZES, default="size-5")
    book_court.optional_int("--quarters", default=4)
    book_court.optional_int("--quarter-minutes", default=15)
    book_court.optional_int("--goals-used", default=2)
    book_court.optional_int("--balls-used", default=1)
    book_court.optional_int("--bibs-used", "--shoes-used", default=0)
    booking_leaves(actions, "netball")
