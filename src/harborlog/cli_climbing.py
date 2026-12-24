"""Climbing wall bookings parser leaves."""

from __future__ import annotations

from harborlog import climbing
from harborlog.cli_common import Subparsers, sport_leaves


def add_climbing_commands(commands: Subparsers) -> None:
    actions, add_wall, book_wall = sport_leaves(commands, "climbing", "wall", guests="climbers")
    add_wall.choice("--kind", climbing.WALL_KINDS, default="mixed")
    add_wall.required_int("--capacity --height-cm --routes")
    add_wall.optional_int("--auto-belays --harness-sets --shoe-pairs --harness-cents --shoe-cents")
    book_wall.choice("--discipline", climbing.DISCIPLINES, default="boulder")
    book_wall.level_choice()
    book_wall.optional("--instructor")
    book_wall.optional_int(
        "--youngest-age --routes-used=1 --auto-belays-used --harnesses-used", "--shoes-used"
    )
