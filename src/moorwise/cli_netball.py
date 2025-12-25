"""Netball court bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import (
    Subparsers,
    booking_leaves,
    choice,
    flag,
    level_choice,
    optional,
    optional_int,
    purpose_choice,
    required_int,
    venue_group,
)


def add_netball_commands(commands: Subparsers) -> None:
    netball, add_court, book_court = venue_group(
        commands,
        "netball",
        "netball courts",
        unit="court",
        label="netball court",
        guests="players",
    )
    choice(add_court, "--kind", ["indoor", "outdoor"], default="indoor")
    choice(add_court, "--court-size", ["full", "half"], default="full")
    choice(
        add_court,
        "--surface",
        ["maple", "synthetic", "acrylic", "asphalt"],
        default="synthetic",
    )
    required_int(add_court, "--capacity", "--length-cm", "--width-cm")
    optional_int(add_court, "--ceiling-cm", "--spectator-seats", default=0)
    optional_int(add_court, "--goal-posts", default=2)
    optional_int(add_court, "--ring-height-cm", default=305)
    flag(add_court, "--floodlit", "--scoreboard", "--post-padding")
    optional_int(add_court, "--balls-available", "--bib-sets", "--shoe-pairs", default=0)
    required_int(add_court, "--hourly-cents", "--deposit-cents")
    optional_int(add_court, "--ball-cents", "--bib-cents", "--shoe-cents", default=0)
    choice(
        book_court,
        "--format",
        ["seven-a-side", "fast5", "shooting-practice"],
        default="seven-a-side",
    )
    purpose_choice(book_court)
    choice(book_court, "--division", ["women", "men", "mixed", "junior"], default="women")
    level_choice(book_court)
    optional(book_court, "--coach", "--umpire", "--second-umpire")
    optional_int(book_court, "--youngest-age", "--wind-knots", "--extra-time-minutes", default=0)
    choice(book_court, "--ball-size", ["size-4", "size-5"], default="size-5")
    optional_int(book_court, "--quarters", default=4)
    optional_int(book_court, "--quarter-minutes", default=15)
    optional_int(book_court, "--goals-used", default=2)
    optional_int(book_court, "--balls-used", default=1)
    optional_int(book_court, "--bibs-used", "--shoes-used", default=0)
    booking_leaves(netball, "netball")
