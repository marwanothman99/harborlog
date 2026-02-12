"""Lacrosse field bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import Subparsers, booking_leaves, venue_leaves


def add_lacrosse_commands(commands: Subparsers) -> None:
    lacrosse, add_field, book_field = venue_leaves(
        commands,
        "lacrosse",
        "lacrosse fields",
        unit="field",
        label="lacrosse field",
        guests="players",
    )
    add_field.choice("--kind", ["outdoor", "indoor", "box"], default="outdoor")
    add_field.choice(
        "--surface",
        ["grass", "turf", "sport-court", "concrete"],
        default="turf",
    )
    add_field.optional_int("--capacity", default=24)
    add_field.optional_int("--length-cm", default=10000)
    add_field.optional_int("--width-cm", default=5500)
    add_field.optional_int("--ceiling-cm", "--spectator-seats", default=0)
    add_field.optional_int("--goals", default=2)
    add_field.flag("--floodlit", "--scoreboard", "--shot-clock", "--boards")
    add_field.optional_int(
        "--balls-available",
        "--stick-sets",
        "--helmet-sets",
        "--glove-pairs",
        "--goalie-sets",
        default=0,
    )
    add_field.required_int("--hourly-cents", "--deposit-cents")
    add_field.optional_int(
        "--ball-cents",
        "--stick-cents",
        "--helmet-cents",
        "--glove-cents",
        "--goalie-cents",
        default=0,
    )
    book_field.choice("--format", ["tens", "sevens", "sixes", "box"], default="tens")
    book_field.purpose_choice()
    book_field.choice("--division", ["men", "women", "mixed", "junior"], default="men")
    book_field.choice("--contact", ["full", "limited", "no-contact"], default="full")
    book_field.level_choice()
    book_field.optional("--coach", "--referee")
    book_field.optional_int("--youngest-age", "--wind-knots", default=0)
    book_field.optional_int("--periods", default=4)
    book_field.optional_int("--period-minutes", default=12)
    book_field.optional_int("--goals-used", "--balls-used", default=2)
    book_field.optional_int(
        "--sticks-used",
        "--helmets-used",
        "--gloves-used",
        "--goalie-sets-used",
        default=0,
    )
    booking_leaves(lacrosse, "lacrosse")
