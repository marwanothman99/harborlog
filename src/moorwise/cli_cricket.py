"""Cricket ground bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import (
    Subparsers,
    booking_leaves,
    choice,
    flag,
    level_choice,
    optional,
    optional_int,
    purpose_choice,
    required_int,
    venue_group,
)


def add_cricket_commands(commands: Subparsers) -> None:
    cricket, add_ground, book_ground = venue_group(
        commands,
        "cricket",
        "cricket grounds",
        unit="ground",
        label="cricket ground",
        guests="players",
    )
    choice(add_ground, "--kind", ["oval", "junior", "indoor"], default="oval")
    required_int(add_ground, "--capacity", "--boundary-m", "--pitch-length-cm")
    choice(
        add_ground,
        "--surface",
        ["grass", "hybrid", "artificial", "synthetic"],
        default="grass",
    )
    optional_int(add_ground, "--ceiling-cm", "--spectator-seats", "--changing-rooms", default=0)
    flag(add_ground, "--floodlit", "--scoreboard", "--pitch-covers")
    optional_int(add_ground, "--sightscreens", "--nets", default=0)
    optional_int(
        add_ground,
        "--bat-sets",
        "--pad-sets",
        "--glove-pairs",
        "--helmet-sets",
        "--stump-sets",
        "--balls-available",
        default=0,
    )
    required_int(add_ground, "--hourly-cents", "--deposit-cents")
    optional_int(
        add_ground,
        "--bat-cents",
        "--pad-cents",
        "--glove-cents",
        "--helmet-cents",
        "--stump-cents",
        "--ball-cents",
        default=0,
    )
    choice(
        book_ground,
        "--format",
        ["eleven-a-side", "eight-a-side", "six-a-side", "nets-practice"],
        default="eleven-a-side",
    )
    purpose_choice(book_ground)
    choice(book_ground, "--division", ["men", "women", "mixed", "junior"], default="mixed")
    level_choice(book_ground)
    optional(book_ground, "--coach", "--umpire", "--second-umpire", "--scorer")
    optional_int(book_ground, "--overs", default=20)
    optional_int(book_ground, "--innings", default=2)
    optional_int(book_ground, "--youngest-age", "--wind-knots", "--nets-used", default=0)
    choice(book_ground, "--ball-type", ["leather", "synthetic", "tennis"], default="leather")
    optional_int(
        book_ground,
        "--bats-used",
        "--pads-used",
        "--gloves-used",
        "--helmets-used",
        "--stumps-used",
        default=0,
    )
    optional_int(book_ground, "--balls-used", default=1)
    booking_leaves(cricket, "cricket")
