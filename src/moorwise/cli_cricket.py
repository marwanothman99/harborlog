"""Cricket ground bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import Subparsers, booking_leaves, venue_leaves


def add_cricket_commands(commands: Subparsers) -> None:
    cricket, add_ground, book_ground = venue_leaves(
        commands,
        "cricket",
        "cricket grounds",
        unit="ground",
        label="cricket ground",
        guests="players",
    )
    add_ground.choice("--kind", ["oval", "junior", "indoor"], default="oval")
    add_ground.required_int("--capacity", "--boundary-m", "--pitch-length-cm")
    add_ground.choice(
        "--surface",
        ["grass", "hybrid", "artificial", "synthetic"],
        default="grass",
    )
    add_ground.optional_int("--ceiling-cm", "--spectator-seats", "--changing-rooms", default=0)
    add_ground.flag("--floodlit", "--scoreboard", "--pitch-covers")
    add_ground.optional_int("--sightscreens", "--nets", default=0)
    add_ground.optional_int(
        "--bat-sets",
        "--pad-sets",
        "--glove-pairs",
        "--helmet-sets",
        "--stump-sets",
        "--balls-available",
        default=0,
    )
    add_ground.required_int("--hourly-cents", "--deposit-cents")
    add_ground.optional_int(
        "--bat-cents",
        "--pad-cents",
        "--glove-cents",
        "--helmet-cents",
        "--stump-cents",
        "--ball-cents",
        default=0,
    )
    book_ground.choice(
        "--format",
        ["eleven-a-side", "eight-a-side", "six-a-side", "nets-practice"],
        default="eleven-a-side",
    )
    book_ground.purpose_choice()
    book_ground.choice("--division", ["men", "women", "mixed", "junior"], default="mixed")
    book_ground.level_choice()
    book_ground.optional("--coach", "--umpire", "--second-umpire", "--scorer")
    book_ground.optional_int("--overs", default=20)
    book_ground.optional_int("--innings", default=2)
    book_ground.optional_int("--youngest-age", "--wind-knots", "--nets-used", default=0)
    book_ground.choice("--ball-type", ["leather", "synthetic", "tennis"], default="leather")
    book_ground.optional_int(
        "--bats-used",
        "--pads-used",
        "--gloves-used",
        "--helmets-used",
        "--stumps-used",
        default=0,
    )
    book_ground.optional_int("--balls-used", default=1)
    booking_leaves(cricket, "cricket")
