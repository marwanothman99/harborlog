"""Australian rules football oval bookings parser leaves."""

from __future__ import annotations

from moorwise import australian_football
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_australian_football_commands(commands: Subparsers) -> None:
    australian, add_oval, book_oval = sport_leaves(commands, "australian-football", "oval")
    add_oval.choice("--kind", australian_football.OVAL_KINDS, default="full")
    add_oval.choice("--surface", australian_football.SURFACES, default="grass")
    add_oval.required_int("--capacity", "--length-cm", "--width-cm")
    add_oval.optional_int("--post-sets", default=2)
    add_oval.optional_int(
        "--changing-rooms", "--spectator-seats", "--interchange-benches", default=0
    )
    add_oval.flag("--floodlit", "--scoreboard", "--padded-posts", "--siren")
    add_oval.optional_int(
        "--balls-available",
        "--bib-sets",
        "--mouthguards",
        "--boot-pairs",
        "--headgear-sets",
        default=0,
    )
    add_oval.required_int("--hourly-cents", "--deposit-cents")
    add_oval.optional_int(
        "--ball-cents",
        "--bib-cents",
        "--mouthguard-cents",
        "--boot-cents",
        "--headgear-cents",
        default=0,
    )
    book_oval.choice(
        "--format",
        australian_football.FORMATS,
        default="18-a-side",
    )
    book_oval.purpose_choice()
    book_oval.choice("--division", australian_football.DIVISIONS, default="mixed")
    book_oval.level_choice()
    book_oval.optional(
        "--coach", "--field-umpire", "--boundary-umpire", "--goal-umpire", "--timekeeper"
    )
    book_oval.optional_int("--youngest-age", "--wind-knots", "--extra-time-minutes", default=0)
    book_oval.choice("--contact", australian_football.CONTACTS, default="modified")
    book_oval.choice("--restart", australian_football.RESTARTS, default="centre-bounce")
    book_oval.choice("--ball-size", australian_football.BALL_SIZES, default="size-5")
    book_oval.optional_int("--quarters", default=4)
    book_oval.optional_int("--quarter-minutes", default=20)
    book_oval.flag("--send-off")
    book_oval.optional_int("--mercy-rule-points", default=0)
    book_oval.optional_int("--post-sets-used", default=2)
    book_oval.optional_int("--balls-used", default=1)
    book_oval.optional_int(
        "--bibs-used",
        "--mouthguards-used",
        "--boots-used",
        "--headgear-used",
        default=0,
    )
    booking_leaves(australian, "australian football")
