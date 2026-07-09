"""Command-line entry point: parse, call a handler, format, exit.

Exit codes: 0 answered, 1 negative/partial answer, 2 unusable input or
environment. Argparse itself exits 2 on malformed flags, which matches.

Parser construction is split by command group into the ``cli_*``
modules; this module owns the global options and ``main`` (the
read-only classification lives in ``cli_readonly``).
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from collections.abc import Sequence

from moorwise import __version__, actors, completions, manpage
from moorwise.cli_admin import add_admin_commands
from moorwise.cli_archery import add_archery_commands
from moorwise.cli_australian_football import add_australian_football_commands
from moorwise.cli_badminton import add_badminton_commands
from moorwise.cli_bandy import add_bandy_commands
from moorwise.cli_baseball import add_baseball_commands
from moorwise.cli_basketball import add_basketball_commands
from moorwise.cli_bobsleigh import add_bobsleigh_commands
from moorwise.cli_boxing import add_boxing_commands
from moorwise.cli_broomball import add_broomball_commands
from moorwise.cli_climbing import add_climbing_commands
from moorwise.cli_core import add_core_commands
from moorwise.cli_cricket import add_cricket_commands
from moorwise.cli_curling import add_curling_commands
from moorwise.cli_dodgeball import add_dodgeball_commands
from moorwise.cli_facilities import add_facilities_commands
from moorwise.cli_fencing import add_fencing_commands
from moorwise.cli_field_hockey import add_field_hockey_commands
from moorwise.cli_figure_skating import add_figure_skating_commands
from moorwise.cli_floorball import add_floorball_commands
from moorwise.cli_futsal import add_futsal_commands
from moorwise.cli_gaelic_football import add_gaelic_football_commands
from moorwise.cli_golf import add_golf_commands
from moorwise.cli_handball import add_handball_commands
from moorwise.cli_hurling import add_hurling_commands
from moorwise.cli_ice_dance import add_ice_dance_commands
from moorwise.cli_ice_hockey import add_ice_hockey_commands
from moorwise.cli_ice_stock import add_ice_stock_commands
from moorwise.cli_jobs import add_jobs_commands
from moorwise.cli_korfball import add_korfball_commands
from moorwise.cli_lacrosse import add_lacrosse_commands
from moorwise.cli_leisure import add_leisure_commands
from moorwise.cli_luge import add_luge_commands
from moorwise.cli_martial_arts import add_martial_arts_commands
from moorwise.cli_netball import add_netball_commands
from moorwise.cli_operations import add_operations_commands
from moorwise.cli_photo import add_photo_commands
from moorwise.cli_pickleball import add_pickleball_commands
from moorwise.cli_readonly import is_read_only
from moorwise.cli_ringette import add_ringette_commands
from moorwise.cli_rink_hockey import add_rink_hockey_commands
from moorwise.cli_roller_hockey import add_roller_hockey_commands
from moorwise.cli_rowing import add_rowing_commands
from moorwise.cli_rugby import add_rugby_commands
from moorwise.cli_runtime import (
    _append_error_log,
    _configure_logging,
    _log_outcome,
    _resolve_config,
)
from moorwise.cli_services import add_services_commands
from moorwise.cli_shinty import add_shinty_commands
from moorwise.cli_short_track import add_short_track_commands
from moorwise.cli_skeleton import add_skeleton_commands
from moorwise.cli_ski_jumping import add_ski_jumping_commands
from moorwise.cli_sledge_hockey import add_sledge_hockey_commands
from moorwise.cli_softball import add_softball_commands
from moorwise.cli_speed_skating import add_speed_skating_commands
from moorwise.cli_spinning import add_spinning_commands
from moorwise.cli_squash import add_squash_commands
from moorwise.cli_synchronized_skating import add_synchronized_skating_commands
from moorwise.cli_table_tennis import add_table_tennis_commands
from moorwise.cli_tchoukball import add_tchoukball_commands
from moorwise.cli_volleyball import add_volleyball_commands
from moorwise.cli_wellness import add_wellness_commands
from moorwise.errors import MoorwiseError
from moorwise.handlers import dispatch
from moorwise.render import render_json, render_text
from moorwise.store import connect


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="moorwise", description="Marina berth and vessel operations."
    )
    parser.add_argument("--version", action="version", version=__version__)
    # Global options default to None so main can tell a supplied flag
    # from an absent one and apply flag > environment > config file >
    # built-in default (see moorwise.config).
    parser.add_argument(
        "--config",
        default=None,
        metavar="PATH",
        help="config file (default: $MOORWISE_CONFIG or "
        "~/.config/moorwise/config.toml when present)",
    )
    parser.add_argument(
        "--db",
        default=None,
        help="database path (default: $MOORWISE_DB, config db, or moorwise.db)",
    )
    parser.add_argument("--json", action="store_true", default=None, help="machine-readable output")
    parser.add_argument(
        "--no-json",
        action="store_false",
        dest="json",
        help="human-readable output, overriding config json = true",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="log each command and its outcome to stderr",
    )
    parser.add_argument(
        "--log-format",
        choices=["text", "json"],
        default=None,
        help="log line format on stderr (default: config log_format or text)",
    )
    parser.add_argument(
        "--actor",
        default=None,
        help="who is making this change (recorded in the audit trail; "
        "default: $MOORWISE_ACTOR, config actor, or local-owner)",
    )
    parser.add_argument(
        "--error-log",
        default=None,
        help="append one JSON line per failed command to PATH "
        "(or $MOORWISE_ERROR_LOG or config error_log; "
        "code/message/command only, no secrets)",
    )
    parser.add_argument(
        "--actor-token",
        default=None,
        help="actor token, required in strict mode when the actor has one "
        "set (prefer --actor-token-file or $MOORWISE_ACTOR_TOKEN: argv "
        "is visible in shell history and the process list)",
    )
    parser.add_argument(
        "--actor-token-file",
        default=None,
        metavar="PATH",
        help="read the actor token from a private file (mode 0600 or "
        "stricter, one line); cannot be combined with --actor-token",
    )
    parser.set_defaults(action="")
    commands = parser.add_subparsers(dest="command", required=True)

    add_core_commands(commands)
    add_operations_commands(commands)
    add_services_commands(commands)
    add_facilities_commands(commands)
    add_jobs_commands(commands)
    add_leisure_commands(commands)
    add_photo_commands(commands)
    add_wellness_commands(commands)
    add_climbing_commands(commands)
    add_squash_commands(commands)
    add_spinning_commands(commands)
    add_martial_arts_commands(commands)
    add_boxing_commands(commands)
    add_rowing_commands(commands)
    add_fencing_commands(commands)
    add_archery_commands(commands)
    add_badminton_commands(commands)
    add_basketball_commands(commands)
    add_golf_commands(commands)
    add_table_tennis_commands(commands)
    add_volleyball_commands(commands)
    add_dodgeball_commands(commands)
    add_pickleball_commands(commands)
    add_handball_commands(commands)
    add_futsal_commands(commands)
    add_lacrosse_commands(commands)
    add_rugby_commands(commands)
    add_softball_commands(commands)
    add_field_hockey_commands(commands)
    add_cricket_commands(commands)
    add_baseball_commands(commands)
    add_gaelic_football_commands(commands)
    add_netball_commands(commands)
    add_australian_football_commands(commands)
    add_hurling_commands(commands)
    add_korfball_commands(commands)
    add_shinty_commands(commands)
    add_bandy_commands(commands)
    add_tchoukball_commands(commands)
    add_floorball_commands(commands)
    add_rink_hockey_commands(commands)
    add_roller_hockey_commands(commands)
    add_ice_hockey_commands(commands)
    add_broomball_commands(commands)
    add_ringette_commands(commands)
    add_sledge_hockey_commands(commands)
    add_curling_commands(commands)
    add_ice_stock_commands(commands)
    add_speed_skating_commands(commands)
    add_short_track_commands(commands)
    add_ice_dance_commands(commands)
    add_synchronized_skating_commands(commands)
    add_figure_skating_commands(commands)
    add_bobsleigh_commands(commands)
    add_luge_commands(commands)
    add_skeleton_commands(commands)
    add_ski_jumping_commands(commands)
    add_admin_commands(commands)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        _resolve_config(args)
    except MoorwiseError as exc:
        # The config itself is unusable, so nothing downstream (logging
        # format, error log) can be trusted to be configured yet; the
        # typed error still leaves through the usual contract, in JSON
        # when the operator asked for it on the command line.
        if args.json:
            print(render_json(exc.as_dict()), file=sys.stderr)
        else:
            print(f"error [{exc.code}]: {exc.message}", file=sys.stderr)
        return exc.exit_status
    logger = _configure_logging(verbose=args.verbose, log_format=args.log_format)
    if args.command == "completions":
        # Generated from the parser alone: no database is opened, so
        # this works before init and never creates or migrates one.
        script = completions.generate(parser, args.shell)
        _log_outcome(logger, args, "ok")
        if args.json:
            print(render_json({"shell": args.shell, "script": script}))
        else:
            print(script, end="")
        return 0
    if args.command == "man":
        # Same contract as completions: parser-only, no database.
        page = manpage.generate(parser)
        _log_outcome(logger, args, "ok")
        if args.json:
            print(render_json({"format": "roff", "page": page}))
        else:
            print(page, end="")
        return 0
    read_only = is_read_only(args.command, args.action)
    try:
        conn = connect(args.db, read_only=read_only)
        try:
            access = "read" if read_only else "write"
            if args.command == "actor" and args.action in {
                "register",
                "role",
                "deactivate",
                "reactivate",
                "strict",
                "set-token",
                "clear-token",
            }:
                access = "admin"
            # health/doctor are read-only probes reporting counts and
            # integrity only; they must answer (unhealthy) even when the
            # database is too corrupt to read the actor registry.
            if args.command not in {"health", "doctor"}:
                actors.authorize(conn, args.actor, access, token=args.actor_token or None)
            payload = dispatch(conn, args.actor, args)
            _log_outcome(logger, args, "ok")
        finally:
            conn.close()
    except MoorwiseError as exc:
        _log_outcome(logger, args, exc.code)
        _append_error_log(
            args.error_log, args, code=exc.code, message=exc.message, exit_status=exc.exit_status
        )
        if args.json:
            print(render_json(exc.as_dict()), file=sys.stderr)
        else:
            print(f"error [{exc.code}]: {exc.message}", file=sys.stderr)
        return exc.exit_status
    except sqlite3.Error as exc:
        # Constraint and integrity failures are unusable input, not crashes:
        # they leave through the same typed contract as validation errors.
        _log_outcome(logger, args, "db_error")
        _append_error_log(args.error_log, args, code="db_error", message=str(exc), exit_status=2)
        if args.json:
            print(
                render_json({"error": "db_error", "message": str(exc)}),
                file=sys.stderr,
            )
        else:
            print(f"error [db_error]: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        _log_outcome(logger, args, "io_error")
        _append_error_log(args.error_log, args, code="io_error", message=str(exc), exit_status=2)
        print(f"error [io_error]: {exc}", file=sys.stderr)
        return 2
    print(render_json(payload) if args.json else render_text(payload))
    # A partial answer (some CSV rows rejected) is exit 1, not success.
    if isinstance(payload, dict) and payload.get("errors"):
        errors = payload["errors"]
        count = len(errors) if isinstance(errors, list) else 1
        _append_error_log(
            args.error_log,
            args,
            code="partial_error",
            message=f"partial answer: {count} row(s) rejected",
            exit_status=1,
        )
        return 1
    # A broken audit chain is a negative answer with a full report,
    # not a crash: the payload above names the first broken entry.
    if args.command == "audit" and args.action == "verify" and isinstance(payload, dict):
        if payload.get("status") == "verified":
            return 0
        _append_error_log(
            args.error_log,
            args,
            code="audit_chain_broken",
            message=f"audit chain broken at entry {payload.get('first_broken_id')}",
            exit_status=1,
        )
        return 1
    # Doctor is a deep check: problems are a negative answer (exit 1)
    # with the full report above, not a crash. Warnings alone stay 0.
    if args.command == "doctor" and isinstance(payload, dict):
        if payload.get("status") == "ok":
            return 0
        problems = payload.get("problems")
        count = len(problems) if isinstance(problems, list) else 1
        _append_error_log(
            args.error_log,
            args,
            code="doctor_problems",
            message=f"doctor found {count} problem(s)",
            exit_status=1,
        )
        return 1
    # Health is a probe: unhealthy is a negative answer, not a crash.
    if args.command == "health" and isinstance(payload, dict):
        if payload.get("status") == "healthy":
            return 0
        _append_error_log(
            args.error_log,
            args,
            code="unhealthy",
            message="health probe reported unhealthy",
            exit_status=1,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
