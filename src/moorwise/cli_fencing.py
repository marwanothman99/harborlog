"""Fencing hall bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import Subparsers, booking_leaves, venue_leaves


def add_fencing_commands(commands: Subparsers) -> None:
    fencing, add_hall, book_hall = venue_leaves(
        commands,
        "fencing",
        "fencing halls",
        unit="hall",
        label="fencing hall",
        guests="fencers",
    )
    add_hall.choice("--kind", ["foil", "epee", "sabre", "mixed"], default="mixed")
    add_hall.required_int("--capacity", "--pistes")
    add_hall.choice("--floor", ["sprung", "metal", "vinyl"], default="sprung")
    add_hall.flag("--electric")
    add_hall.optional_int("--scoring-boxes", "--mask-sets", "--jacket-sets", default=0)
    add_hall.optional_int("--weapon-sets", default=0)
    add_hall.required_int("--hourly-cents", "--deposit-cents")
    add_hall.optional_int("--mask-cents", "--jacket-cents", "--weapon-cents", default=0)
    book_hall.choice("--weapon", ["foil", "epee", "sabre"], default="foil")
    book_hall.choice("--format", ["bout", "lesson", "training", "tournament"], default="training")
    book_hall.level_choice()
    book_hall.optional("--coach")
    book_hall.optional_int("--youngest-age", default=0)
    book_hall.optional_int("--pistes-used", default=1)
    book_hall.optional_int(
        "--scoring-boxes-used",
        "--masks-used",
        "--jackets-used",
        "--weapons-used",
        default=0,
    )
    booking_leaves(fencing, "fencing")
