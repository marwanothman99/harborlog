"""Martial arts studio bookings parser leaves."""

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


def add_martial_arts_commands(
    commands: argparse._SubParsersAction,  # type: ignore[type-arg]
) -> None:
    martial = actions(subcommand(commands, "martial-arts", "martial arts studios"))
    add_studio = martial.add_parser("add-studio", help="add a martial arts studio")
    required(add_studio, "--code", "--name")
    choice(add_studio, "--kind", ["tatami", "ring", "cage", "mixed"], default="mixed")
    required_int(add_studio, "--capacity", "--mat-area-sqm")
    required_int(add_studio, "--hourly-cents", "--deposit-cents")
    optional_int(add_studio, "--heavy-bags", "--glove-pairs", "--shin-guard-sets", default=0)
    flag(add_studio, "--allows-sparring")
    optional_int(add_studio, "--glove-cents", "--shin-guard-cents", default=0)
    studios = list_action(martial, "studios", "list martial arts studios")
    optional(studios, "--status", "--kind")
    id_leaf(martial, "show-studio", "show one martial arts studio")
    status_leaf(martial, "studio-status", "set martial arts studio status")
    book_studio = martial.add_parser("book", help="book a martial arts studio")
    required_int(book_studio, "--studio", "--customer", "--students")
    required(book_studio, "--starts", "--ends")
    choice(
        book_studio,
        "--discipline",
        [
            "karate",
            "judo",
            "taekwondo",
            "boxing",
            "muay-thai",
            "jiu-jitsu",
            "aikido",
            "kung-fu",
            "mma",
        ],
        default="karate",
    )
    choice(
        book_studio,
        "--level",
        ["beginner", "intermediate", "advanced", "all-levels"],
        default="all-levels",
    )
    optional(book_studio, "--instructor")
    optional_int(book_studio, "--youngest-age", default=0)
    flag(book_studio, "--sparring")
    optional_int(book_studio, "--bags-used", "--gloves-used", "--shin-guards-used", default=0)
    booking_leaves(martial, "martial arts")
