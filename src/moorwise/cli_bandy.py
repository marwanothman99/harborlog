"""Bandy rink bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_bandy_commands(commands: Subparsers) -> None:
    bandy, add_rink, book_rink = sport_leaves(commands, "bandy", "rink")
    add_rink.choice("--kind", ["outdoor", "indoor", "rink"], default="outdoor")
    add_rink.choice(
        "--surface",
        ["natural-ice", "artificial-ice", "synthetic-ice"],
        default="artificial-ice",
    )
    add_rink.required_int("--capacity", "--length-cm", "--width-cm")
    add_rink.optional_int(
        "--ceiling-cm", "--spectator-seats", "--changing-rooms", "--penalty-boxes", default=0
    )
    add_rink.optional_int("--goals", default=2)
    add_rink.flag("--floodlit", "--scoreboard", "--goal-nets", "--boards", "--resurfacer")
    add_rink.optional_int(
        "--balls-available",
        "--stick-sets",
        "--helmet-sets",
        "--bib-sets",
        "--skate-pairs",
        "--keeper-kits",
        default=0,
    )
    add_rink.required_int("--hourly-cents", "--deposit-cents")
    add_rink.optional_int(
        "--ball-cents",
        "--stick-cents",
        "--helmet-cents",
        "--bib-cents",
        "--skate-cents",
        "--keeper-kit-cents",
        default=0,
    )
    book_rink.choice(
        "--format",
        ["eleven-a-side", "seven-a-side", "rink-bandy", "skills-practice"],
        default="eleven-a-side",
    )
    book_rink.purpose_choice()
    book_rink.choice("--division", ["men", "women", "mixed", "junior"], default="men")
    book_rink.level_choice()
    book_rink.optional("--coach", "--referee", "--linesman")
    book_rink.optional_int("--youngest-age", "--extra-time-minutes", "--wind-knots", default=0)
    book_rink.flag("--penalty-strokes", "--sin-bin", "--ice-resurfaced")
    book_rink.optional_int("--halves", default=2)
    book_rink.optional_int("--half-minutes", default=45)
    book_rink.optional_int("--goals-used", default=2)
    book_rink.optional_int("--balls-used", default=1)
    book_rink.optional_int(
        "--sticks-used",
        "--helmets-used",
        "--bibs-used",
        "--skates-used",
        "--keeper-kits-used",
        default=0,
    )
    booking_leaves(bandy, "bandy")
