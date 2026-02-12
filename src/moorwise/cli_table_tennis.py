"""Table tennis hall bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import Subparsers, booking_leaves, venue_leaves


def add_table_tennis_commands(commands: Subparsers) -> None:
    table_tennis, add_hall, book_hall = venue_leaves(
        commands,
        "table-tennis",
        "table tennis halls",
        unit="hall",
        label="table tennis hall",
        guests="players",
    )
    add_hall.choice("--kind", ["indoor", "outdoor"], default="indoor")
    add_hall.choice("--floor", ["sprung-wood", "synthetic", "concrete"], default="synthetic")
    add_hall.optional_int("--tables", default=1)
    add_hall.optional_int("--spectator-seats", default=0)
    add_hall.flag("--air-conditioned")
    add_hall.optional_int("--bat-sets", "--shoe-pairs", "--balls-available", "--robots", default=0)
    add_hall.required_int("--hourly-cents", "--deposit-cents")
    add_hall.optional_int("--bat-cents", "--ball-cents", "--shoe-cents", "--robot-cents", default=0)
    book_hall.optional_int("--tables-used", default=1)
    book_hall.choice("--format", ["singles", "doubles"], default="singles")
    book_hall.purpose_choice()
    book_hall.choice("--scoring", ["games-11", "games-21"], default="games-11")
    book_hall.optional_int("--best-of", default=5)
    book_hall.level_choice()
    book_hall.optional("--coach", "--umpire")
    book_hall.optional_int("--youngest-age", default=0)
    book_hall.choice("--ball-type", ["plastic", "celluloid"], default="plastic")
    book_hall.optional_int("--wind-knots", default=0)
    book_hall.optional_int("--bats-used", "--shoes-used", "--robots-used", default=0)
    book_hall.optional_int("--balls-used", default=1)
    booking_leaves(table_tennis, "table tennis")
