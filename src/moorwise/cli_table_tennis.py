"""Table tennis hall bookings parser leaves."""

from __future__ import annotations

from moorwise import table_tennis
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_table_tennis_commands(commands: Subparsers) -> None:
    actions, add_hall, book_hall = sport_leaves(commands, "table-tennis", "hall")
    add_hall.choice("--kind", table_tennis.HALL_KINDS, default="indoor")
    add_hall.choice("--floor", table_tennis.FLOORS, default="synthetic")
    add_hall.optional_int("--tables=1 --spectator-seats")
    add_hall.flag("--air-conditioned")
    add_hall.optional_int("--bat-sets --shoe-pairs --balls-available --robots")
    add_hall.required_int("--hourly-cents --deposit-cents")
    add_hall.optional_int("--bat-cents --ball-cents --shoe-cents --robot-cents")
    book_hall.optional_int("--tables-used", default=1)
    book_hall.choice("--format", table_tennis.FORMATS, default="singles")
    book_hall.purpose_choice()
    book_hall.choice("--scoring", table_tennis.SCORING, default="games-11")
    book_hall.optional_int("--best-of", default=5)
    book_hall.level_choice()
    book_hall.optional("--coach --umpire")
    book_hall.optional_int("--youngest-age")
    book_hall.choice("--ball-type", table_tennis.BALL_TYPES, default="plastic")
    book_hall.optional_int("--wind-knots --bats-used --shoes-used --robots-used --balls-used=1")
    booking_leaves(actions, "table tennis")
