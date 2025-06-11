"""Command-line entry point: parse, call a handler, format, exit.

Exit codes: 0 answered, 1 negative/partial answer, 2 unusable input or
environment. Argparse itself exits 2 on malformed flags, which matches.

Parser construction is split by command group into the ``cli_*``
modules; this module owns the global options, the read-only
classification, and ``main``.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sqlite3
import sys
from collections.abc import Sequence
from datetime import datetime, timezone

from moorwise import __version__, actors, completions, manpage
from moorwise.cli_admin import add_admin_commands
from moorwise.cli_core import add_core_commands
from moorwise.cli_facilities import add_facilities_commands
from moorwise.cli_jobs import add_jobs_commands
from moorwise.cli_leisure import add_leisure_commands
from moorwise.cli_operations import add_operations_commands
from moorwise.cli_services import add_services_commands
from moorwise.config import choose_config_path, load_config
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
        default=os.environ.get("MOORWISE_ACTOR_TOKEN", ""),
        help="actor token, required in strict mode when the actor has one "
        "set (prefer $MOORWISE_ACTOR_TOKEN over the command line)",
    )
    parser.set_defaults(action="")
    commands = parser.add_subparsers(dest="command", required=True)

    add_core_commands(commands)
    add_operations_commands(commands)
    add_services_commands(commands)
    add_facilities_commands(commands)
    add_jobs_commands(commands)
    add_leisure_commands(commands)
    add_admin_commands(commands)
    return parser


class JsonLogFormatter(logging.Formatter):
    """One JSON object per log line, for log collectors.

    Carries the structured fields the CLI attaches to each record
    (``event``, ``command``, ``action``, ``outcome``) alongside the
    human message, so a line is parseable without regexes.
    """

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            ),
            "level": record.levelname.lower(),
            "logger": record.name,
            "event": getattr(record, "event", "log"),
            "message": record.getMessage(),
        }
        for field in ("command", "action", "outcome"):
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = value
        return json.dumps(payload, sort_keys=True)


def _configure_logging(*, verbose: bool, log_format: str) -> logging.Logger:
    """Point the ``moorwise`` logger at stderr in the chosen format.

    Replaces any handler a previous ``main`` call installed, so repeated
    in-process calls never duplicate lines. Text format is unchanged
    from the original ``basicConfig`` layout.
    """
    logger = logging.getLogger("moorwise")
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    handler = logging.StreamHandler(sys.stderr)
    if log_format == "json":
        handler.setFormatter(JsonLogFormatter())
    else:
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO if verbose else logging.WARNING)
    return logging.getLogger("moorwise.cli")


def _log_outcome(logger: logging.Logger, args: argparse.Namespace, outcome: str) -> None:
    logger.info(
        "command=%s action=%s outcome=%s",
        args.command,
        args.action,
        outcome,
        extra={
            "event": "command_outcome",
            "command": args.command,
            "action": args.action,
            "outcome": outcome,
        },
    )


def _append_error_log(
    path: str,
    args: argparse.Namespace,
    *,
    code: str,
    message: str,
    exit_status: int,
) -> None:
    """Append one JSON line for a failed command to the error log.

    Only the stable code, human message, command/action, and exit
    status are recorded — never argv, the actor token, or other
    secrets; the token is also scrubbed from the message itself in
    case a validation error echoed it. A log that cannot be written
    warns on stderr but never masks the command's own outcome. New
    files are created mode 0600, like the database.
    """
    if not path:
        return
    token = getattr(args, "actor_token", "")
    if token:
        message = message.replace(token, "[redacted]")
    record = {
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "level": "error",
        "event": "command_failed",
        "code": code,
        "message": message,
        "command": args.command,
        "action": args.action,
        "exit_status": exit_status,
    }
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.write(fd, (json.dumps(record, sort_keys=True) + "\n").encode())
        finally:
            os.close(fd)
    except OSError as exc:
        print(f"warning: cannot write error log {path}: {exc}", file=sys.stderr)


def _resolve_config(args: argparse.Namespace) -> None:
    """Fill absent global options from environment, then config file.

    Flags already parsed win; each remaining option takes its
    environment variable when set, then the config-file value, then
    the built-in default. ``--error-log ""`` and an empty
    ``$MOORWISE_ERROR_LOG`` explicitly disable a config error log.
    Raises the config module's typed errors for a named-but-missing
    or invalid file.
    """
    path, required = choose_config_path(args.config, os.environ)
    config = load_config(path, required=required)
    if args.db is None:
        args.db = os.environ.get("MOORWISE_DB") or config.db or "moorwise.db"
    if args.actor is None:
        args.actor = os.environ.get("MOORWISE_ACTOR") or config.actor or "local-owner"
    if args.json is None:
        args.json = config.json if config.json is not None else False
    if args.log_format is None:
        args.log_format = config.log_format or "text"
    if args.error_log is None:
        env_error_log = os.environ.get("MOORWISE_ERROR_LOG")
        args.error_log = env_error_log if env_error_log is not None else (config.error_log or "")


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
    read_only = (
        args.command in {"doctor", "health", "metrics", "export", "report", "audit"}
        or args.action
        in {
            "list",
            "show",
            "queue",
            "sla",
            "recurring",
            "matches",
            "availability",
            "tank-list",
            "space-list",
            "staff-list",
            "shift-list",
            "venue-list",
            "areas",
            "show-area",
            "rooms",
            "show-room",
            "catering-items",
            "show-catering-item",
            "catering-lines",
            "show-equipment",
            "rentals",
            "bookings",
            "entries",
            "results",
            "candidates",
            "moves",
            "expiring",
            "expired",
            "compliance",
            "assignments",
            "slot-list",
            "listings",
            "offers",
            "visits",
            "due",
            "containers",
            "deposits",
            "collections",
            "issues",
            "overdue",
            "boats",
            "events",
            "actions",
            "readiness",
            "tiers",
            "discount",
            "lines",
            "open",
            "spots",
            "zones",
            "permits",
            "occupancy",
            "summary",
            "latest",
            "payments",
            "preference",
            "redemptions",
            "account",
            "accounts",
            "daily",
            "gale-days",
            "equipment",
            "plans",
            "jobs",
            "routes",
            "checks",
            "products",
            "batches",
            "low-stock",
            "sales",
            "machines",
            "cycles",
            "on",
            "next",
            "range",
            "expenses",
            "actual",
            "overspent",
            "yearly",
            "book-value",
            "logs",
            "monthly",
            "alerts",
            "checkouts",
            "trips",
            "tickets",
            "check-voucher",
            "items",
            "warranty",
            "packages",
            "rates",
            "open-charges",
            "award",
            "hires",
            "catches",
            "check-permit",
            "departures",
            "stands",
            "slots",
            "stays",
            "weekly",
            "payroll",
            "statement",
            "insurance",
            "export-customers",
            "export-berths",
            "check",
            "quote",
            "lifts",
            "show-lift",
            "inspections",
            "defects",
            "work-jobs",
            "show-booking",
            "weather-check",
            "bays",
            "show-bay",
            "decks",
            "show-deck",
            "show-boat",
            "show-trip",
            "lanes",
            "show-lane",
            "courts",
            "show-court",
            "motors",
            "show-motor",
            "readings",
            "show-rental",
            "units",
            "show-unit",
            "screenings",
            "show-screening",
        }
        or (args.command in {"fuel", "yard", "waste"} and args.action in {"status", "report"})
        or (
            args.command
            in {
                "event",
                "pass",
                "tariff",
                "locker",
                "service",
                "mooring",
                "credit",
                "winter",
                "trailer",
                "regatta",
                "deposit",
                "dunning",
                "ramp",
                "gym",
                "clubhouse",
                "ice-bait",
                "buoy",
                "helipad",
                "observatory",
                "pool",
                "court",
                "bowling",
                "water-taxi",
                "outboard",
                "bait-freezer",
                "pressure-wash",
                "cinema",
            }
            and args.action in {"report", "list"}
        )
    )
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
