"""Korfball court bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import Subparsers, booking_leaves, venue_leaves


def add_korfball_commands(commands: Subparsers) -> None:
    korfball, add_court, book_court = venue_leaves(
        commands,
        "korfball",
        "korfball courts",
        unit="court",
        label="korfball court",
        guests="players",
    )
    add_court.choice("--kind", ["indoor", "outdoor", "beach"], default="indoor")
    add_court.choice("--court-size", ["full", "half"], default="full")
    add_court.choice(
        "--surface",
        ["maple", "synthetic", "artificial-grass", "acrylic", "sand"],
        default="synthetic",
    )
    add_court.required_int("--capacity", "--length-cm", "--width-cm")
    add_court.optional_int("--ceiling-cm", "--spectator-seats", default=0)
    add_court.optional_int("--korfs", default=2)
    add_court.optional_int("--korf-height-cm", default=350)
    add_court.flag("--floodlit", "--scoreboard", "--shot-clock", "--post-padding")
    add_court.optional_int("--balls-available", "--bib-sets", "--shoe-pairs", default=0)
    add_court.required_int("--hourly-cents", "--deposit-cents")
    add_court.optional_int("--ball-cents", "--bib-cents", "--shoe-cents", default=0)
    book_court.choice(
        "--format",
        ["eight-a-side", "four-a-side", "mono-korfball", "shooting-practice"],
        default="eight-a-side",
    )
    book_court.purpose_choice()
    book_court.choice("--division", ["mixed", "junior", "masters"], default="mixed")
    book_court.level_choice()
    book_court.optional("--coach", "--referee", "--second-referee")
    book_court.optional_int("--youngest-age", "--wind-knots", "--extra-time-minutes", default=0)
    book_court.choice("--ball-size", ["size-4", "size-5"], default="size-5")
    book_court.optional_int("--halves", default=2)
    book_court.optional_int("--half-minutes", default=25)
    book_court.optional_int("--korfs-used", default=2)
    book_court.optional_int("--shot-clock-seconds", default=0)
    book_court.optional_int("--balls-used", default=1)
    book_court.optional_int("--bibs-used", "--shoes-used", default=0)
    booking_leaves(korfball, "korfball")
