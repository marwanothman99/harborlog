"""Indoor golf simulator bay bookings parser leaves."""

from __future__ import annotations

from moorwise import golf
from moorwise.cli_common import Subparsers, booking_leaves, venue_leaves


def add_golf_commands(commands: Subparsers) -> None:
    actions, add_bay, book_bay = venue_leaves(
        commands,
        "golf-sim",
        "indoor golf simulator bays",
        unit="bay",
        label="golf simulator bay",
        guests="golfers",
    )
    add_bay.choice("--kind", golf.BAY_KINDS, default="standard")
    add_bay.required_int("--capacity --screen-width-cm --hourly-cents --deposit-cents")
    add_bay.optional_int("--launch-monitors=1 --spectator-seats")
    add_bay.flag("--auto-tee --putting-green")
    add_bay.optional_int(
        "--left-handed-sets --right-handed-sets --shoe-pairs --ball-packs-available",
        "--club-cents --shoe-cents --ball-pack-cents",
    )
    book_bay.choice(
        "--format",
        golf.FORMATS,
        default="stroke-play",
    )
    book_bay.choice(
        "--purpose",
        golf.PURPOSES,
        default="round",
    )
    book_bay.level_choice()
    book_bay.optional("--coach")
    book_bay.optional_int("--holes", default=18)
    book_bay.choice("--tee", golf.TEES, default="regular")
    book_bay.optional_int(
        "--slope-rating=113 --youngest-age --left-handed-golfers",
        "--left-club-sets-used --right-club-sets-used --shoes-used",
        "--ball-packs-used=1",
    )
    book_bay.flag("--auto-tee-used --putting-green-used")
    booking_leaves(actions, "golf simulator", deposit_label="golf simulator")
