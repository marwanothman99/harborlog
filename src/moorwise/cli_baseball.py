"""Baseball diamond bookings parser leaves."""

from __future__ import annotations

from moorwise import baseball
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_baseball_commands(commands: Subparsers) -> None:
    actions, add_diamond, book_diamond = sport_leaves(commands, "baseball", "diamond")
    add_diamond.choice("--kind", baseball.DIAMOND_KINDS, default="regulation")
    add_diamond.required_int("--capacity --base-distance-m --mound-distance-m --fence-distance-m")
    add_diamond.choice("--surface", baseball.SURFACES, default="grass")
    add_diamond.optional_int("--spectator-seats")
    add_diamond.flag("--floodlit --scoreboard --backstop")
    add_diamond.optional_int(
        "--dugouts=2 --bullpens --batting-cages --bat-sets --glove-pairs",
        "--helmet-sets --catcher-kits --pitching-machines --balls-available",
    )
    add_diamond.required_int("--hourly-cents --deposit-cents")
    add_diamond.optional_int(
        "--bat-cents --glove-cents --helmet-cents " "--catcher-cents --ball-cents --machine-cents",
    )
    book_diamond.match_choices(
        baseball.FORMATS, baseball.DIVISIONS, format_default="nine-a-side", division_default="men"
    )
    book_diamond.optional("--coach --umpire --base-umpire")
    book_diamond.optional_int("--innings=9 --youngest-age --pitch-limit --mercy-rule-runs")
    book_diamond.choice("--bat-material", baseball.BAT_MATERIALS, default="wood")
    book_diamond.flag("--designated-hitter")
    book_diamond.optional_int(
        "--wind-knots --bats-used --gloves-used --helmets-used --catcher-kits-used",
        "--machines-used --balls-used=1",
    )
    booking_leaves(actions, "baseball")
