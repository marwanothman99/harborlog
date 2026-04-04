"""Ice stock lane bookings parser leaves."""

from __future__ import annotations

from moorwise import ice_stock
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_ice_stock_commands(commands: Subparsers) -> None:
    actions, add_lane, book_lane = sport_leaves(commands, "ice-stock", "lane")
    add_lane.choice("--kind", ice_stock.LANE_KINDS, default="indoor")
    add_lane.choice("--lane-size", ice_stock.LANE_SIZES, default="championship")
    add_lane.choice("--surface", ice_stock.SURFACES, default="artificial-ice")
    add_lane.required_int("--capacity", "--length-cm", "--width-cm")
    add_lane.optional_int("--ceiling-cm", default=0)
    add_lane.optional_int("--targets", default=2)
    add_lane.optional_int("--spectator-seats", "--changing-rooms", default=0)
    add_lane.flag("--floodlit", "--scoreboard", "--target-markings", "--boards", "--resurfacer")
    add_lane.optional_int(
        "--stocks-available",
        "--shoe-pairs",
        "--glove-sets",
        "--bib-sets",
        "--measuring-kits",
        default=0,
    )
    add_lane.required_int("--hourly-cents", "--deposit-cents")
    add_lane.optional_int(
        "--stock-cents",
        "--shoe-cents",
        "--glove-cents",
        "--bib-cents",
        "--measuring-kit-cents",
        default=0,
    )
    book_lane.choice("--format", ice_stock.FORMATS, default="team-game")
    book_lane.purpose_choice()
    book_lane.choice("--division", ice_stock.DIVISIONS, default="mixed")
    book_lane.level_choice()
    book_lane.optional("--coach", "--referee", "--second-referee")
    book_lane.optional_int("--youngest-age", "--extra-time-minutes", "--wind-knots", default=0)
    book_lane.optional_int("--game-ends", default=6)
    book_lane.optional_int("--end-minutes", default=12)
    book_lane.flag("--tiebreak-end", "--lane-prepared")
    book_lane.optional_int("--throwing-distance-cm", default=2450)
    book_lane.optional_int("--targets-used", default=2)
    book_lane.optional_int(
        "--stocks-used",
        "--shoes-used",
        "--gloves-used",
        "--bibs-used",
        "--measuring-kits-used",
        default=0,
    )
    booking_leaves(actions, "ice-stock")
