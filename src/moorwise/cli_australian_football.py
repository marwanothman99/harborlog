"""Australian rules football oval bookings parser leaves."""

from __future__ import annotations

from moorwise.cli_common import Subparsers, booking_leaves, venue_leaves


def add_australian_football_commands(commands: Subparsers) -> None:
    australian, add_oval, book_oval = venue_leaves(
        commands,
        "australian-football",
        "australian football ovals",
        unit="oval",
        label="australian football oval",
        plural_label="australian football ovals",
        guests="players",
    )
    add_oval.choice("--kind", ["full", "reduced", "training"], default="full")
    add_oval.choice("--surface", ["grass", "hybrid", "artificial"], default="grass")
    add_oval.required_int("--capacity", "--length-cm", "--width-cm")
    add_oval.optional_int("--post-sets", default=2)
    add_oval.optional_int(
        "--changing-rooms", "--spectator-seats", "--interchange-benches", default=0
    )
    add_oval.flag("--floodlit", "--scoreboard", "--padded-posts", "--siren")
    add_oval.optional_int(
        "--balls-available",
        "--bib-sets",
        "--mouthguards",
        "--boot-pairs",
        "--headgear-sets",
        default=0,
    )
    add_oval.required_int("--hourly-cents", "--deposit-cents")
    add_oval.optional_int(
        "--ball-cents",
        "--bib-cents",
        "--mouthguard-cents",
        "--boot-cents",
        "--headgear-cents",
        default=0,
    )
    book_oval.choice(
        "--format",
        ["18-a-side", "16-a-side", "12-a-side", "9-a-side"],
        default="18-a-side",
    )
    book_oval.purpose_choice()
    book_oval.choice("--division", ["men", "women", "mixed", "junior"], default="mixed")
    book_oval.level_choice()
    book_oval.optional(
        "--coach", "--field-umpire", "--boundary-umpire", "--goal-umpire", "--timekeeper"
    )
    book_oval.optional_int("--youngest-age", "--wind-knots", "--extra-time-minutes", default=0)
    book_oval.choice("--contact", ["full-contact", "modified", "non-contact"], default="modified")
    book_oval.choice("--restart", ["centre-bounce", "throw-up", "ball-up"], default="centre-bounce")
    book_oval.choice("--ball-size", ["size-2", "size-3", "size-4", "size-5"], default="size-5")
    book_oval.optional_int("--quarters", default=4)
    book_oval.optional_int("--quarter-minutes", default=20)
    book_oval.flag("--send-off")
    book_oval.optional_int("--mercy-rule-points", default=0)
    book_oval.optional_int("--post-sets-used", default=2)
    book_oval.optional_int("--balls-used", default=1)
    book_oval.optional_int(
        "--bibs-used",
        "--mouthguards-used",
        "--boots-used",
        "--headgear-used",
        default=0,
    )
    booking_leaves(australian, "australian football")
