"""Climbing wall bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import Subparsers, booking_leaves, venue_leaves


def add_climbing_commands(commands: Subparsers) -> None:
    climbing, add_wall, book_wall = venue_leaves(
        commands,
        "climbing",
        "climbing walls",
        unit="wall",
        label="climbing wall",
        guests="climbers",
    )
    add_wall.choice("--kind", ["boulder", "top-rope", "lead", "mixed"], default="mixed")
    add_wall.required_int("--capacity", "--height-cm", "--routes")
    add_wall.required_int("--hourly-cents", "--deposit-cents")
    add_wall.optional_int("--auto-belays", "--harness-sets", "--shoe-pairs", default=0)
    add_wall.optional_int("--harness-cents", "--shoe-cents", default=0)
    book_wall.choice("--discipline", ["boulder", "top-rope", "lead"], default="boulder")
    book_wall.level_choice()
    book_wall.optional("--instructor")
    book_wall.optional_int("--youngest-age", default=0)
    book_wall.optional_int("--routes-used", default=1)
    book_wall.optional_int("--auto-belays-used", "--harnesses-used", "--shoes-used", default=0)
    booking_leaves(climbing, "climbing")
