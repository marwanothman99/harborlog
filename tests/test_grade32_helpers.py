"""Grade round 32: the venue parser shell owns its shared options.

The hourly rate and deposit every venue table carries, the sport
booking tail, and the measured-rectangle add options used to be
restated in every family parser module; they are declared once in
``cli_common`` now. These tests pin the shell shapes, the gym's
deposit-free exception, the derived article, and the single-sourced
job statuses, so a family cannot silently drift from the shell.
"""

from __future__ import annotations

import argparse
import pathlib

import pytest

from moorwise import (
    antifouling,
    carpentry,
    cli_common,
    diving,
    electronics,
    engines,
    job_bookings,
    plumbing,
    rigging,
    valeting,
)
from moorwise.cli import build_parser


def _parser() -> tuple[argparse.ArgumentParser, cli_common.Subparsers]:
    parser = argparse.ArgumentParser()
    return parser, parser.add_subparsers(dest="command", required=True)


def _leaf(parser: argparse.ArgumentParser, command: str, action: str) -> argparse.ArgumentParser:
    for sub in parser._actions:
        if isinstance(sub, argparse._SubParsersAction):
            group = sub.choices[command]
            for inner in group._actions:
                if isinstance(inner, argparse._SubParsersAction):
                    return inner.choices[action]
    raise AssertionError(f"no leaf {command} {action}")


def _options(leaf: argparse.ArgumentParser) -> dict[str, argparse.Action]:
    return {name: action for action in leaf._actions for name in action.option_strings}


def test_venue_shell_declares_hourly_and_deposit_once() -> None:
    parser, subs = _parser()
    cli_common.venue_group(subs, "arcade", "rooms", unit="room", label="arcade room")
    args = parser.parse_args(
        [
            "arcade",
            "add-room",
            "--code",
            "A1",
            "--name",
            "One",
            "--hourly-cents",
            "5000",
            "--deposit-cents",
            "10000",
        ]
    )
    assert (args.hourly_cents, args.deposit_cents) == (5000, 10000)
    with pytest.raises(SystemExit):
        parser.parse_args(["arcade", "add-room", "--code", "A1", "--name", "One"])


def test_venue_shell_without_deposits_takes_hourly_only() -> None:
    parser, subs = _parser()
    cli_common.venue_group(subs, "gym", "rooms", unit="room", label="gym room", deposits=False)
    args = parser.parse_args(
        ["gym", "add-room", "--code", "G1", "--name", "One", "--hourly-cents", "3000"]
    )
    assert args.hourly_cents == 3000
    assert not hasattr(args, "deposit_cents")


def test_real_gym_leaf_has_no_deposit_and_bandy_has_both() -> None:
    parser = build_parser()
    gym = _options(_leaf(parser, "gym", "add-room"))
    assert "--hourly-cents" in gym and "--deposit-cents" not in gym
    bandy = _options(_leaf(parser, "bandy", "add-rink"))
    assert bandy["--hourly-cents"].required and bandy["--deposit-cents"].required
    for name in ("--capacity", "--length-cm", "--width-cm"):
        assert bandy[name].required


def test_sport_leaves_carry_the_booking_tail_and_dimensions() -> None:
    parser, subs = _parser()
    group, add, book = cli_common.sport_leaves(subs, "ice-hockey", "rink", dimensions=True)
    del add, book
    args = parser.parse_args(
        [
            "ice-hockey",
            "add-rink",
            "--code",
            "R1",
            "--name",
            "North",
            "--hourly-cents",
            "9000",
            "--deposit-cents",
            "18000",
            "--capacity",
            "30",
            "--length-cm",
            "6000",
            "--width-cm",
            "3000",
        ]
    )
    assert (args.capacity, args.length_cm, args.width_cm) == (30, 6000, 3000)
    for action in ("list", "show", "cancel", "complete", "return-deposit", "report"):
        assert action in group.choices
    args = parser.parse_args(["ice-hockey", "invoice", "4", "--due", "2027-01-31"])
    assert (args.id, args.due) == (4, "2027-01-31")


def test_booking_tail_article_derives_from_the_label() -> None:
    parser, subs = _parser()
    venue = cli_common.actions(cli_common.subcommand(subs, "archery", "ranges"))
    cli_common.booking_leaves(venue, "archery")
    helps = {choice.dest: choice.help for choice in venue._choices_actions}
    assert helps["cancel"] == "cancel an archery booking"
    parser, subs = _parser()
    venue = cli_common.actions(cli_common.subcommand(subs, "bandy", "rinks"))
    cli_common.booking_leaves(venue, "bandy")
    helps = {choice.dest: choice.help for choice in venue._choices_actions}
    assert helps["cancel"] == "cancel a bandy booking"


def test_job_statuses_are_single_sourced() -> None:
    for module in (
        antifouling,
        carpentry,
        diving,
        electronics,
        engines,
        plumbing,
        rigging,
        valeting,
    ):
        assert module.JOB_STATUSES is job_bookings.JOB_STATUSES


def test_metrics_is_documented_once() -> None:
    commands = pathlib.Path("docs/commands.md").read_text(encoding="utf-8")
    assert commands.count("- `metrics` —") == 1
