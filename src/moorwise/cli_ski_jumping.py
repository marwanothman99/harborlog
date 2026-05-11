"""Ski jumping hill bookings parser leaves.

The add-hill leaf declares the hill's landing surface, size,
hill size, K-point, inrun and outrun beside its judge tower,
wind measurement, scoreboard, chairlift, snowmaking and
inrun refrigeration; the book leaf declares the format,
purpose, division and level, the coach and officials, the
rounds and start gate, wind compensation and prepared inrun,
wind, and the skis and kit the jumpers hire."""

from __future__ import annotations

from moorwise import ski_jumping
from moorwise.cli_common import Subparsers, booking_leaves, sport_leaves


def add_ski_jumping_commands(commands: Subparsers) -> None:
    actions, add_hill, book_hill = sport_leaves(commands, "ski-jumping", "hill", guests="jumpers")
    add_hill.choice("--kind", ski_jumping.HILL_KINDS, default="snow")
    add_hill.choice("--hill-size", ski_jumping.HILL_SIZES, default="large")
    add_hill.required_int("--capacity --hill-size-m --k-point-m --inrun-length-m")
    add_hill.required_int("--outrun-length-m")
    add_hill.optional_int("--spectator-seats --changing-rooms")
    add_hill.flag("--floodlit --judge-tower --wind-measurement --scoreboard --chairlift")
    add_hill.flag("--snowmaking --inrun-refrigeration")
    add_hill.optional_int("--ski-pairs --helmet-sets --suit-sets --glove-sets --boot-sets")
    add_hill.required_int("--hourly-cents --deposit-cents")
    add_hill.optional_int("--ski-cents --helmet-cents --suit-cents --glove-cents --boot-cents")
    book_hill.choice("--format", ski_jumping.FORMATS, default="individual")
    book_hill.choice("--purpose", ski_jumping.PURPOSES, default="competition")
    book_hill.choice("--division", ski_jumping.DIVISIONS, default="men")
    book_hill.level_choice()
    book_hill.optional("--coach --referee --judge --technical-delegate")
    book_hill.optional_int("--youngest-age --wind-knots")
    book_hill.optional_int("--rounds=2 --gate-number=20")
    book_hill.flag("--wind-compensation --inrun-prepared")
    book_hill.optional_int("--skis-used --helmets-used --suits-used --gloves-used --boots-used")
    booking_leaves(actions, "ski-jumping")
