"""Boxing ring bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import Subparsers, booking_leaves, venue_leaves


def add_boxing_commands(commands: Subparsers) -> None:
    boxing, add_ring, book_ring = venue_leaves(
        commands,
        "boxing",
        "boxing rings",
        unit="ring",
        label="boxing ring",
        guests="boxers",
    )
    add_ring.choice("--kind", ["competition", "training", "fitness"], default="training")
    add_ring.required_int("--capacity", "--size-cm", "--hourly-cents", "--deposit-cents")
    add_ring.optional_int("--ropes", default=4)
    add_ring.optional_int("--glove-pairs", "--headgear-sets", default=0)
    add_ring.optional_int("--glove-cents", "--headgear-cents", default=0)
    book_ring.choice(
        "--format",
        ["sparring", "bout", "technical", "fitness"],
        default="technical",
    )
    book_ring.level_choice()
    book_ring.optional("--coach")
    book_ring.optional_int("--youngest-age", default=0)
    book_ring.optional_int("--rounds", default=1)
    book_ring.optional_int("--gloves-used", "--headgear-used", default=0)
    booking_leaves(boxing, "boxing")
