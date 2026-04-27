"""Boxing ring bookings parser leaves."""

from __future__ import annotations

from moorwise import boxing
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_boxing_commands(commands: Subparsers) -> None:
    actions, add_ring, book_ring = sport_leaves(commands, "boxing", "ring", guests="boxers")
    add_ring.choice("--kind", boxing.RING_KINDS, default="training")
    add_ring.required_int("--capacity --size-cm --hourly-cents --deposit-cents")
    add_ring.optional_int("--ropes=4 --glove-pairs --headgear-sets --glove-cents --headgear-cents")
    book_ring.choice(
        "--format",
        boxing.FORMATS,
        default="technical",
    )
    book_ring.level_choice()
    book_ring.optional("--coach")
    book_ring.optional_int("--youngest-age --rounds=1 --gloves-used --headgear-used")
    booking_leaves(actions, "boxing")
