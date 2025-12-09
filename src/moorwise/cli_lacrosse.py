"""Lacrosse field bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import (
    Subparsers,
    booking_leaves,
    choice,
    flag,
    level_choice,
    optional,
    optional_int,
    required_int,
    venue_group,
)


def add_lacrosse_commands(commands: Subparsers) -> None:
    lacrosse, add_field, book_field = venue_group(
        commands,
        "lacrosse",
        "lacrosse fields",
        unit="field",
        label="lacrosse field",
        guests="players",
    )
    choice(add_field, "--kind", ["outdoor", "indoor", "box"], default="outdoor")
    choice(
        add_field,
        "--surface",
        ["grass", "turf", "sport-court", "concrete"],
        default="turf",
    )
    optional_int(add_field, "--capacity", default=24)
    optional_int(add_field, "--length-cm", default=10000)
    optional_int(add_field, "--width-cm", default=5500)
    optional_int(add_field, "--ceiling-cm", "--spectator-seats", default=0)
    optional_int(add_field, "--goals", default=2)
    flag(add_field, "--floodlit")
    flag(add_field, "--scoreboard")
    flag(add_field, "--shot-clock")
    flag(add_field, "--boards")
    optional_int(
        add_field,
        "--balls-available",
        "--stick-sets",
        "--helmet-sets",
        "--glove-pairs",
        "--goalie-sets",
        default=0,
    )
    required_int(add_field, "--hourly-cents", "--deposit-cents")
    optional_int(
        add_field,
        "--ball-cents",
        "--stick-cents",
        "--helmet-cents",
        "--glove-cents",
        "--goalie-cents",
        default=0,
    )
    choice(book_field, "--format", ["tens", "sevens", "sixes", "box"], default="tens")
    choice(
        book_field,
        "--purpose",
        ["match", "practice", "coaching", "tournament"],
        default="match",
    )
    choice(book_field, "--division", ["men", "women", "mixed", "junior"], default="men")
    choice(book_field, "--contact", ["full", "limited", "no-contact"], default="full")
    level_choice(book_field)
    optional(book_field, "--coach", "--referee")
    optional_int(book_field, "--youngest-age", "--wind-knots", default=0)
    optional_int(book_field, "--periods", default=4)
    optional_int(book_field, "--period-minutes", default=12)
    optional_int(book_field, "--goals-used", default=2)
    optional_int(book_field, "--balls-used", default=2)
    optional_int(
        book_field,
        "--sticks-used",
        "--helmets-used",
        "--gloves-used",
        "--goalie-sets-used",
        default=0,
    )
    booking_leaves(lacrosse, "lacrosse")
