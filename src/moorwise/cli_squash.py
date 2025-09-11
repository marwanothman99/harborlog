"""Squash court bookings parser leaves."""

from __future__ import annotations

import argparse

from moorwise.cli_common import (
    actions,
    booking_leaves,
    choice,
    flag,
    id_leaf,
    list_action,
    optional,
    optional_int,
    required,
    required_int,
    status_leaf,
    subcommand,
)


def add_squash_commands(
    commands: argparse._SubParsersAction,  # type: ignore[type-arg]
) -> None:
    squash = actions(subcommand(commands, "squash", "squash courts"))
    add_court = squash.add_parser("add-court", help="add a squash court")
    required(add_court, "--code", "--name")
    choice(add_court, "--kind", ["singles", "doubles"], default="singles")
    required_int(add_court, "--width-cm")
    choice(add_court, "--back-wall", ["glass", "plaster"], default="plaster")
    choice(add_court, "--floor", ["maple", "synthetic"], default="maple")
    optional_int(add_court, "--spectator-seats", default=0)
    flag(add_court, "--air-conditioned")
    optional_int(add_court, "--racket-sets", "--eyewear-sets", "--balls-available", default=0)
    required_int(add_court, "--hourly-cents", "--deposit-cents")
    optional_int(add_court, "--racket-cents", "--ball-cents", "--eyewear-cents", default=0)
    courts = list_action(squash, "courts", "list squash courts")
    optional(courts, "--status", "--kind")
    id_leaf(squash, "show-court", "show one squash court")
    status_leaf(squash, "court-status", "set squash court status")
    book_court = squash.add_parser("book", help="book a squash court")
    required_int(book_court, "--court", "--customer", "--players")
    required(book_court, "--starts", "--ends")
    choice(book_court, "--format", ["singles", "doubles"], default="singles")
    choice(book_court, "--purpose", ["match", "practice", "coaching"], default="match")
    choice(book_court, "--scoring", ["par-11", "english-9"], default="par-11")
    optional_int(book_court, "--best-of", default=5)
    optional(book_court, "--coach")
    optional_int(book_court, "--youngest-age", default=0)
    optional_int(book_court, "--rackets-used", "--eyewear-used", default=0)
    optional_int(book_court, "--balls-used", default=1)
    booking_leaves(squash, "squash")
