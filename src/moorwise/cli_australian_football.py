"""Australian rules football oval bookings parser leaves."""

from __future__ import annotations

from moorwise import australian_football
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_australian_football_commands(commands: Subparsers) -> None:
    australian, add_oval, book_oval = sport_leaves(commands, "australian-football", "oval")
    add_oval.choice("--kind", australian_football.OVAL_KINDS, default="full")
    add_oval.choice("--surface", australian_football.SURFACES, default="grass")
    add_oval.required_int("--capacity --length-cm --width-cm")
    add_oval.optional_int("--post-sets=2 --changing-rooms --spectator-seats --interchange-benches")
    add_oval.flag("--floodlit --scoreboard --padded-posts --siren")
    add_oval.optional_int(
        "--balls-available --bib-sets --mouthguards --boot-pairs " "--headgear-sets"
    )
    add_oval.required_int("--hourly-cents --deposit-cents")
    add_oval.optional_int(
        "--ball-cents --bib-cents --mouthguard-cents --boot-cents " "--headgear-cents"
    )
    book_oval.match_choices(
        australian_football.FORMATS,
        australian_football.DIVISIONS,
        format_default="18-a-side",
        division_default="mixed",
    )
    book_oval.optional("--coach --field-umpire --boundary-umpire --goal-umpire --timekeeper")
    book_oval.optional_int("--youngest-age --wind-knots --extra-time-minutes")
    book_oval.choice("--contact", australian_football.CONTACTS, default="modified")
    book_oval.choice("--restart", australian_football.RESTARTS, default="centre-bounce")
    book_oval.choice("--ball-size", australian_football.BALL_SIZES, default="size-5")
    book_oval.optional_int("--quarters=4 --quarter-minutes=20")
    book_oval.flag("--send-off")
    book_oval.optional_int(
        "--mercy-rule-points --post-sets-used=2 --balls-used=1 --bibs-used",
        "--mouthguards-used --boots-used --headgear-used",
    )
    booking_leaves(australian, "australian football")
