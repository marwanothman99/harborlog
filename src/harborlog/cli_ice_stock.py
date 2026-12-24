"""Ice stock lane bookings parser leaves."""

from __future__ import annotations

from harborlog import ice_stock
from harborlog.cli_common import Subparsers, sport_leaves


def add_ice_stock_commands(commands: Subparsers) -> None:
    actions, add_lane, book_lane = sport_leaves(commands, "ice-stock", "lane", dimensions=True)
    add_lane.choice("--kind", ice_stock.LANE_KINDS, default="indoor")
    add_lane.choice("--lane-size", ice_stock.LANE_SIZES, default="championship")
    add_lane.choice("--surface", ice_stock.SURFACES, default="artificial-ice")
    add_lane.optional_int("--ceiling-cm --targets=2 --spectator-seats --changing-rooms")
    add_lane.flag("--floodlit --scoreboard --target-markings --boards --resurfacer")
    add_lane.optional_int(
        "--stocks-available --shoe-pairs --glove-sets --bib-sets " "--measuring-kits"
    )
    add_lane.optional_int(
        "--stock-cents --shoe-cents --glove-cents --bib-cents " "--measuring-kit-cents"
    )
    book_lane.match_choices(
        ice_stock.FORMATS, ice_stock.DIVISIONS, format_default="team-game", division_default="mixed"
    )
    book_lane.optional("--coach --referee --second-referee")
    book_lane.optional_int(
        "--youngest-age --extra-time-minutes --wind-knots --game-ends=6", "--end-minutes=12"
    )
    book_lane.flag("--tiebreak-end --lane-prepared")
    book_lane.optional_int(
        "--throwing-distance-cm=2450 --targets-used=2 --stocks-used --shoes-used",
        "--gloves-used --bibs-used --measuring-kits-used",
    )
