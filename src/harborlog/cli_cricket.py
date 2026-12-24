"""Cricket ground bookings parser leaves."""

from __future__ import annotations

from harborlog import cricket
from harborlog.cli_common import Subparsers, sport_leaves


def add_cricket_commands(commands: Subparsers) -> None:
    actions, add_ground, book_ground = sport_leaves(commands, "cricket", "ground")
    add_ground.choice("--kind", cricket.GROUND_KINDS, default="oval")
    add_ground.required_int("--capacity --boundary-m --pitch-length-cm")
    add_ground.choice(
        "--surface",
        cricket.SURFACES,
        default="grass",
    )
    add_ground.optional_int("--ceiling-cm --spectator-seats --changing-rooms")
    add_ground.flag("--floodlit --scoreboard --pitch-covers")
    add_ground.optional_int(
        "--sightscreens --nets --bat-sets --pad-sets --glove-pairs --helmet-sets",
        "--stump-sets --balls-available",
    )
    add_ground.optional_int(
        "--bat-cents --pad-cents --glove-cents --helmet-cents " "--stump-cents --ball-cents",
    )
    book_ground.match_choices(
        cricket.FORMATS, cricket.DIVISIONS, format_default="eleven-a-side", division_default="mixed"
    )
    book_ground.optional("--coach --umpire --second-umpire --scorer")
    book_ground.optional_int("--overs=20 --innings=2 --youngest-age --wind-knots --nets-used")
    book_ground.choice("--ball-type", cricket.BALL_TYPES, default="leather")
    book_ground.optional_int(
        "--bats-used --pads-used --gloves-used --helmets-used --stumps-used", "--balls-used=1"
    )
