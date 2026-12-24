"""Direct tests for the shared CLI parser and handler-route helpers.

These helpers are exercised indirectly by every leaf command, but their
own contracts (defaults, argument shapes, route argument mapping) are
worth pinning directly so a helper change fails here first.
"""

from __future__ import annotations

import argparse
import sqlite3
from dataclasses import FrozenInstanceError
from datetime import date

import pytest

from harborlog import cli_common, handlers, handlers_common, handlers_depth
from harborlog.errors import ValidationError


def _parser() -> tuple[argparse.ArgumentParser, argparse._SubParsersAction]:  # type: ignore[type-arg]
    parser = argparse.ArgumentParser()
    return parser, parser.add_subparsers(dest="command", required=True)


def test_subcommand_sets_command_and_blank_action() -> None:
    parser, subs = _parser()
    leaf = cli_common.subcommand(subs, "thing", "a thing")
    cli_common.actions(leaf).add_parser("go")
    args = parser.parse_args(["thing", "go"])
    assert args.command == "thing"
    assert args.action == "go"

    parser, subs = _parser()
    cli_common.subcommand(subs, "bare", "no actions")
    args = parser.parse_args(["bare"])
    assert (args.command, args.action) == ("bare", "")


def test_list_action_defaults_limit_and_accepts_override() -> None:
    parser, subs = _parser()
    cli_common.list_action(subs, "list", "list things")
    assert parser.parse_args(["list"]).limit == 500
    assert parser.parse_args(["list", "--limit", "7"]).limit == 7


def test_id_leaf_and_id_argument_parse_integer_id() -> None:
    parser, subs = _parser()
    cli_common.id_leaf(subs, "show", "show one")
    assert parser.parse_args(["show", "42"]).id == 42

    leaf = argparse.ArgumentParser()
    cli_common.id_argument(leaf)
    assert leaf.parse_args(["3"]).id == 3
    with pytest.raises(SystemExit):
        leaf.parse_args(["not-an-int"])


def test_required_and_required_int_are_mandatory() -> None:
    leaf = argparse.ArgumentParser()
    cli_common.required(leaf, "--name", "--code")
    cli_common.required_int(leaf, "--count")
    args = leaf.parse_args(["--name", "Ada", "--code", "A1", "--count", "2"])
    assert (args.name, args.code, args.count) == ("Ada", "A1", 2)
    with pytest.raises(SystemExit):
        leaf.parse_args(["--name", "Ada"])


def test_optional_defaults_are_empty_text_and_zero_int() -> None:
    leaf = argparse.ArgumentParser()
    cli_common.optional(leaf, "--note", "--reference")
    cli_common.optional_int(leaf, "--offset")
    cli_common.optional_int(leaf, "--limit", default=25)
    args = leaf.parse_args([])
    assert (args.note, args.reference, args.offset, args.limit) == ("", "", 0, 25)
    args = leaf.parse_args(["--note", "hi", "--offset", "-1"])
    assert (args.note, args.offset) == ("hi", -1)


def test_flag_is_store_true() -> None:
    leaf = argparse.ArgumentParser()
    cli_common.flag(leaf, "--verbose", "--force")
    args = leaf.parse_args([])
    assert (args.verbose, args.force) == (False, False)
    args = leaf.parse_args(["--force"])
    assert (args.verbose, args.force) == (False, True)


def test_choice_with_and_without_default() -> None:
    leaf = argparse.ArgumentParser()
    cli_common.choice(leaf, "--status", ["open", "closed"])
    cli_common.choice(leaf, "--format", ("text", "json"), default="text")
    args = leaf.parse_args([])
    assert args.status is None
    assert args.format == "text"
    args = leaf.parse_args(["--status", "closed", "--format", "json"])
    assert (args.status, args.format) == ("closed", "json")
    with pytest.raises(SystemExit):
        leaf.parse_args(["--status", "pending"])


def test_required_choice_and_positional() -> None:
    leaf = argparse.ArgumentParser()
    cli_common.positional(leaf, "path")
    cli_common.required_choice(leaf, "--kind", ["ice", "bait"])
    args = leaf.parse_args(["data.csv", "--kind", "ice"])
    assert (args.path, args.kind) == ("data.csv", "ice")
    with pytest.raises(SystemExit):
        leaf.parse_args(["data.csv"])


def test_actions_requires_an_action() -> None:
    leaf = argparse.ArgumentParser()
    cli_common.actions(leaf).add_parser("go")
    assert leaf.parse_args(["go"]).action == "go"
    with pytest.raises(SystemExit):
        leaf.parse_args([])


def test_route_records_positional_and_keyword_maps_in_order() -> None:
    def handler(conn: sqlite3.Connection) -> None:
        return None

    built = handlers_common.route(handler, "@actor", "id", limit="limit", status="state")
    assert built.handler is handler
    assert built.positional == ("@actor", "id")
    assert built.keywords == (("limit", "limit"), ("status", "state"))
    with pytest.raises(FrozenInstanceError):
        built.positional = ()  # type: ignore[misc]


def test_dispatch_route_maps_actor_today_and_namespace_values(
    conn: sqlite3.Connection,
) -> None:
    seen: dict[str, object] = {}

    def handler(
        connection: sqlite3.Connection,
        actor: str,
        today: date,
        item_id: int,
        *,
        limit: int,
    ) -> dict[str, object]:
        seen.update(actor=actor, today=today, item_id=item_id, limit=limit)
        assert connection is conn
        return {"ok": True}

    routes = {
        ("thing", "show"): handlers_common.route(handler, "@actor", "@today", "id", limit="limit")
    }
    args = argparse.Namespace(command="thing", action="show", id=9, limit=3)
    payload = handlers_common.dispatch_route(routes, conn, "ada", args)
    assert payload == {"ok": True}
    assert seen == {"actor": "ada", "today": date.today(), "item_id": 9, "limit": 3}


def test_dispatch_route_falls_through_when_no_route_matches(
    conn: sqlite3.Connection,
) -> None:
    routes = {("thing", "show"): handlers_common.route(lambda c: {"ok": True})}
    for command, action in [("thing", "list"), ("other", "show")]:
        args = argparse.Namespace(command=command, action=action)
        assert handlers_common.dispatch_route(routes, conn, "ada", args) is handlers_common.UNROUTED
    assert handlers_common.dispatch_route({}, conn, "ada", args) is handlers_common.UNROUTED


def test_route_same_forwards_attributes_under_their_own_names() -> None:
    def handler(conn: sqlite3.Connection) -> None:
        return None

    built = handlers_common.route(handler, "@actor", same="code name room_id:room")
    assert built.keywords == (("code", "code"), ("name", "name"), ("room_id", "room"))


def test_route_commands_derives_the_set_from_the_table() -> None:
    def handler(conn: sqlite3.Connection) -> None:
        return None

    routes = {
        ("thing", "show"): handlers_common.route(handler),
        ("thing", "list"): handlers_common.route(handler),
        ("other", "show"): handlers_common.route(handler),
    }
    assert handlers_common.route_commands(routes) == {"thing", "other"}
    assert handlers_common.route_commands(routes, "impure") == {"thing", "other", "impure"}


def test_depth_commands_are_the_union_of_the_group_tables() -> None:
    assert "basketball" in handlers_depth.COMMANDS
    assert "csv" in handlers_depth.COMMANDS
    assert "customer" not in handlers_depth.COMMANDS
    assert len(handlers_depth.COMMANDS) == 164


def test_dispatch_show_uses_core_getters_and_rejects_unknown(
    seeded: sqlite3.Connection,
) -> None:
    args = argparse.Namespace(command="customer", action="show", id=1)
    assert handlers.dispatch(seeded, "ada", args)["id"] == 1
    args = argparse.Namespace(command="nope", action="show", id=1)
    with pytest.raises(ValidationError) as caught:
        handlers.dispatch(seeded, "ada", args)
    assert caught.value.code == "unknown_command"


def test_status_and_booking_leaves_build_the_shared_shapes() -> None:
    parser = argparse.ArgumentParser()
    subs = parser.add_subparsers(dest="command", required=True)
    venue = cli_common.actions(cli_common.subcommand(subs, "venue", "a venue"))
    cli_common.status_leaf(venue, "room-status", "set room status")
    cli_common.booking_leaves(venue, "venue")
    args = parser.parse_args(["venue", "room-status", "3", "closed"])
    assert (args.id, args.status) == (3, "closed")
    args = parser.parse_args(["venue", "invoice", "7", "--due", "2027-01-31"])
    assert (args.id, args.due) == (7, "2027-01-31")
    args = parser.parse_args(["venue", "list"])
    assert args.limit == 500
    with pytest.raises(SystemExit):
        parser.parse_args(["venue", "room-status", "3", "retired"])


def test_venue_group_builds_the_shared_shell_and_level_choice() -> None:
    parser, subs = _parser()
    group, add, book = cli_common.venue_group(
        subs,
        "arcade",
        "arcade and game rooms",
        unit="room",
        label="arcade or game room",
        guests="players",
        plural_label="arcade and game rooms",
        status_label="arcade room",
        list_filters=("--status", "--kind"),
        book_required_ints=("--youngest-age",),
    )
    cli_common.level_choice(book)
    cli_common.booking_leaves(group, "arcade")
    args = parser.parse_args(
        [
            "arcade",
            "add-room",
            "--code",
            "A1",
            "--name",
            "Arcade One",
            "--hourly-cents",
            "5000",
            "--deposit-cents",
            "10000",
        ]
    )
    assert (args.code, args.name) == ("A1", "Arcade One")
    args = parser.parse_args(["arcade", "rooms", "--status", "available", "--kind", "vr"])
    assert (args.status, args.kind, args.limit) == ("available", "vr", 500)
    args = parser.parse_args(["arcade", "show-room", "2"])
    assert args.id == 2
    args = parser.parse_args(["arcade", "room-status", "2", "closed"])
    assert (args.id, args.status) == (2, "closed")
    args = parser.parse_args(
        [
            "arcade",
            "book",
            "--room",
            "1",
            "--customer",
            "2",
            "--players",
            "3",
            "--youngest-age",
            "9",
            "--starts",
            "2027-01-01T10:00",
            "--ends",
            "2027-01-01T12:00",
        ]
    )
    assert (args.room, args.customer, args.players, args.youngest_age) == (1, 2, 3, 9)
    assert args.level == "all-levels"
    with pytest.raises(SystemExit):
        parser.parse_args(["arcade", "book", "--room", "1", "--level", "expert"])
    help_text = parser.format_help()
    assert "arcade and game rooms" in help_text


def test_venue_leaves_bind_the_option_helpers() -> None:
    parser, subs = _parser()
    group, add, book = cli_common.venue_leaves(
        subs,
        "baseball",
        "baseball diamonds",
        unit="diamond",
        label="baseball diamond",
        guests="players",
        plural="diamonds",
        plural_label="baseball diamonds",
        book_required_ints=("--innings",),
    )
    add.choice("--kind", ["regulation", "youth"], default="regulation")
    add.required_int("--capacity")
    add.optional("--surface")
    add.optional_int("--dugouts", default=2)
    add.flag("--floodlit", "--scoreboard")
    book.purpose_choice()
    book.level_choice()
    book.optional("--coach", "--umpire")
    book.optional_int("--wind-knots")
    cli_common.booking_leaves(group, "baseball")
    args = parser.parse_args(
        [
            "baseball",
            "add-diamond",
            "--code",
            "D1",
            "--name",
            "One",
            "--capacity",
            "30",
            "--hourly-cents",
            "6000",
            "--deposit-cents",
            "12000",
        ]
    )
    assert (args.kind, args.capacity, args.surface, args.dugouts) == (
        "regulation",
        30,
        "",
        2,
    )
    assert (args.floodlit, args.scoreboard) == (False, False)
    args = parser.parse_args(
        [
            "baseball",
            "book",
            "--diamond",
            "1",
            "--customer",
            "2",
            "--players",
            "18",
            "--innings",
            "9",
            "--starts",
            "2027-01-01T10:00",
            "--ends",
            "2027-01-01T13:00",
        ]
    )
    assert (args.purpose, args.level, args.coach, args.wind_knots) == (
        "match",
        "all-levels",
        "",
        0,
    )
    args = parser.parse_args(["baseball", "diamonds"])
    assert args.limit == 500
    with pytest.raises(SystemExit):
        parser.parse_args(["baseball", "add-diamond", "--kind", "sandlot"])


def test_space_separated_leaf_declarations_keep_order_and_defaults() -> None:
    parser, subs = _parser()
    group, add, book = cli_common.venue_leaves(
        subs,
        "bandy",
        "bandy rinks",
        unit="rink",
        label="bandy rink",
        guests="players",
        plural="rinks",
        plural_label="bandy rinks",
        book_required_ints=("--halves",),
    )
    cli_common.required(add.parser, "--code2 --name2")
    add.required_int("--capacity --length-cm")
    add.optional("--coach --referee")
    add.optional_int("--goals --balls", default=2)
    add.flag("--floodlit --boards")
    book.match_choices(
        ("eleven-a-side", "seven-a-side"),
        ("men", "women", "mixed"),
        format_default="eleven-a-side",
        division_default="men",
    )
    cli_common.booking_leaves(group, "bandy")
    args = parser.parse_args(
        [
            "bandy",
            "add-rink",
            "--code",
            "R1",
            "--name",
            "North",
            "--hourly-cents",
            "7000",
            "--deposit-cents",
            "14000",
            "--code2",
            "X",
            "--name2",
            "Y",
            "--capacity",
            "22",
            "--length-cm",
            "9500",
            "--floodlit",
        ]
    )
    assert (args.capacity, args.length_cm, args.goals, args.balls) == (22, 9500, 2, 2)
    assert (args.coach, args.referee, args.floodlit, args.boards) == ("", "", True, False)
    args = parser.parse_args(
        [
            "bandy",
            "book",
            "--rink",
            "1",
            "--customer",
            "2",
            "--players",
            "22",
            "--halves",
            "2",
            "--starts",
            "2027-01-01T10:00",
            "--ends",
            "2027-01-01T12:00",
        ]
    )
    assert (args.format, args.purpose, args.division, args.level) == (
        "eleven-a-side",
        "match",
        "men",
        "all-levels",
    )
    assert "bandy rinks" in parser.format_help()
