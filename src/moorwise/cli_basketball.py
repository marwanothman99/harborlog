"""Basketball court bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import Subparsers, booking_leaves, venue_leaves


def add_basketball_commands(commands: Subparsers) -> None:
    basketball, add_court, book_court = venue_leaves(
        commands,
        "basketball",
        "basketball courts",
        unit="court",
        label="basketball court",
        guests="players",
    )
    add_court.choice("--kind", ["indoor", "outdoor"], default="indoor")
    add_court.choice("--court-size", ["full", "half"], default="full")
    add_court.choice(
        "--surface",
        ["maple", "synthetic", "asphalt", "concrete"],
        default="synthetic",
    )
    add_court.required_int("--capacity", "--length-cm")
    add_court.optional_int("--ceiling-cm", "--spectator-seats", default=0)
    add_court.optional_int("--hoops", default=2)
    add_court.flag("--floodlit", "--scoreboard", "--shot-clock")
    add_court.optional_int("--balls-available", "--bib-sets", "--shoe-pairs", default=0)
    add_court.required_int("--hourly-cents", "--deposit-cents")
    add_court.optional_int("--ball-cents", "--bib-cents", "--shoe-cents", default=0)
    book_court.choice("--format", ["3x3", "5v5", "shootaround"], default="5v5")
    book_court.purpose_choice()
    book_court.level_choice()
    book_court.optional("--coach", "--referee")
    book_court.optional_int("--youngest-age", "--wind-knots", default=0)
    book_court.choice("--ball-size", ["youth", "women", "men"], default="men")
    book_court.optional_int("--periods", default=4)
    book_court.optional_int("--period-minutes", default=10)
    book_court.optional_int("--hoops-used", default=2)
    book_court.optional_int("--balls-used", default=1)
    book_court.optional_int("--bibs-used", "--shoes-used", default=0)
    booking_leaves(basketball, "basketball")
