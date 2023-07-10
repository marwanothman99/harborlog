"""Command-line entry point: parse, call a handler, format, exit.

Exit codes: 0 answered, 1 negative/partial answer, 2 unusable input or
environment. Argparse itself exits 2 on malformed flags, which matches.
"""

from __future__ import annotations

import argparse
import logging
import os
import sqlite3
import sys
from collections.abc import Sequence

from moorwise import __version__
from moorwise.errors import MoorwiseError
from moorwise.handlers import dispatch
from moorwise.render import render_json, render_text
from moorwise.store import connect


def _sub(
    parent: argparse._SubParsersAction,  # type: ignore[type-arg]
    name: str,
    help_text: str,
) -> argparse.ArgumentParser:
    parser: argparse.ArgumentParser = parent.add_parser(name, help=help_text)
    parser.set_defaults(command=name, action="")
    return parser


def _actions(
    parser: argparse.ArgumentParser,
) -> argparse._SubParsersAction:  # type: ignore[type-arg]
    return parser.add_subparsers(dest="action", required=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="moorwise", description="Marina berth and vessel operations."
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument(
        "--db",
        default=os.environ.get("MOORWISE_DB", "moorwise.db"),
        help="database path (default: $MOORWISE_DB or moorwise.db)",
    )
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="log each command and its outcome to stderr",
    )
    parser.add_argument(
        "--actor",
        default=os.environ.get("MOORWISE_ACTOR", "local-owner"),
        help="who is making this change (recorded in the audit trail)",
    )
    parser.set_defaults(action="")
    commands = parser.add_subparsers(dest="command", required=True)

    _sub(commands, "init", "create or migrate the database")
    _sub(commands, "doctor", "check database integrity")

    customer = _actions(_sub(commands, "customer", "customers"))
    add = customer.add_parser("add", help="add a customer")
    add.add_argument("--name", required=True)
    add.add_argument("--email", required=True)
    add.add_argument("--phone", default="")
    add.add_argument("--kind", default="individual", choices=["individual", "company"])
    add.add_argument("--notes", default="")
    listing = customer.add_parser("list", help="list customers")
    listing.add_argument("--search", default="")
    listing.add_argument("--status", default="")
    listing.add_argument("--limit", type=int, default=500)
    show = customer.add_parser("show", help="show one customer")
    show.add_argument("id", type=int)
    status = customer.add_parser("status", help="set customer status")
    status.add_argument("id", type=int)
    status.add_argument("status", choices=["active", "suspended", "closed"])

    vessel = _actions(_sub(commands, "vessel", "vessels"))
    add = vessel.add_parser("add", help="add a vessel")
    add.add_argument("--customer-id", type=int, required=True)
    add.add_argument("--name", required=True)
    add.add_argument("--registration", required=True)
    add.add_argument("--type", default="sail")
    add.add_argument("--length-cm", type=int, required=True)
    add.add_argument("--beam-cm", type=int, required=True)
    add.add_argument("--draft-cm", type=int, required=True)
    add.add_argument("--insurance-expiry", default="")
    listing = vessel.add_parser("list", help="list vessels")
    listing.add_argument("--customer-id", type=int, default=0)
    listing.add_argument("--limit", type=int, default=500)
    show = vessel.add_parser("show", help="show one vessel")
    show.add_argument("id", type=int)

    berth = _actions(_sub(commands, "berth", "berths"))
    add = berth.add_parser("add", help="add a berth")
    add.add_argument("--code", required=True)
    add.add_argument("--pontoon", required=True)
    add.add_argument("--length-cm", type=int, required=True)
    add.add_argument("--beam-cm", type=int, required=True)
    add.add_argument("--draft-cm", type=int, required=True)
    add.add_argument("--nightly-cents", type=int, required=True)
    add.add_argument("--power", action="store_true")
    add.add_argument("--water", action="store_true")
    listing = berth.add_parser("list", help="list berths")
    listing.add_argument("--pontoon", default="")
    listing.add_argument("--status", default="")
    listing.add_argument("--limit", type=int, default=500)
    show = berth.add_parser("show", help="show one berth")
    show.add_argument("id", type=int)
    status = berth.add_parser("status", help="set berth status")
    status.add_argument("id", type=int)
    status.add_argument("status", choices=["available", "maintenance", "closed"])
    availability = berth.add_parser("availability", help="first free window on a berth")
    availability.add_argument("id", type=int)
    availability.add_argument("--earliest", required=True)
    availability.add_argument("--nights", type=int, required=True)

    reservation = _actions(_sub(commands, "reservation", "reservations"))
    book = reservation.add_parser("book", help="book a berth for a vessel")
    book.add_argument("--vessel-id", type=int, required=True)
    book.add_argument("--berth-id", type=int, required=True)
    book.add_argument("--start", required=True, help="arrival date YYYY-MM-DD")
    book.add_argument("--end", required=True, help="checkout date YYYY-MM-DD")
    listing = reservation.add_parser("list", help="list reservations")
    listing.add_argument("--berth-id", type=int, default=0)
    listing.add_argument("--status", default="")
    listing.add_argument("--from-date", default="")
    listing.add_argument("--to-date", default="")
    listing.add_argument("--limit", type=int, default=500)
    show = reservation.add_parser("show", help="show one reservation")
    show.add_argument("id", type=int)
    for name in ("check-in", "check-out", "cancel", "no-show"):
        item = reservation.add_parser(name, help=f"mark reservation {name}")
        item.add_argument("id", type=int)

    contract = _actions(_sub(commands, "contract", "long-term contracts"))
    create = contract.add_parser("create", help="create a contract")
    create.add_argument("--vessel-id", type=int, required=True)
    create.add_argument("--berth-id", type=int, required=True)
    create.add_argument("--start", required=True)
    create.add_argument("--end", required=True)
    create.add_argument("--monthly-cents", type=int, required=True)
    create.add_argument("--deposit-cents", type=int, default=0)
    create.add_argument("--activate", action="store_true")
    listing = contract.add_parser("list", help="list contracts")
    listing.add_argument("--status", default="")
    listing.add_argument("--limit", type=int, default=500)
    show = contract.add_parser("show", help="show one contract")
    show.add_argument("id", type=int)
    for name in ("activate", "end", "terminate"):
        item = contract.add_parser(name, help=f"{name} a contract")
        item.add_argument("id", type=int)
    bill = contract.add_parser("invoice", help="invoice one contract period")
    bill.add_argument("id", type=int)
    bill.add_argument("--period-start", required=True)
    bill.add_argument("--period-end", required=True)
    bill.add_argument("--due", required=True)
    bill.add_argument("--include-deposit", action="store_true")

    invoice = _actions(_sub(commands, "invoice", "invoices and payments"))
    create = invoice.add_parser("create", help="create a draft invoice")
    create.add_argument("--customer-id", type=int, required=True)
    create.add_argument("--due", required=True)
    create.add_argument(
        "--line",
        action="append",
        required=True,
        help="'description:quantity:unit_cents', repeatable",
    )
    create.add_argument("--tax-basis-points", type=int, default=0)
    listing = invoice.add_parser("list", help="list invoices")
    listing.add_argument("--customer-id", type=int, default=0)
    listing.add_argument("--status", default="")
    listing.add_argument("--overdue-as-of", default="")
    listing.add_argument("--limit", type=int, default=500)
    show = invoice.add_parser("show", help="show one invoice")
    show.add_argument("id", type=int)
    issue = invoice.add_parser("issue", help="issue a draft invoice")
    issue.add_argument("id", type=int)
    issue.add_argument("--date", required=True)
    void = invoice.add_parser("void", help="void an invoice")
    void.add_argument("id", type=int)
    void.add_argument("--reason", required=True)
    pay = invoice.add_parser("pay", help="record a payment")
    pay.add_argument("id", type=int)
    pay.add_argument("--amount-cents", type=int, default=0)
    pay.add_argument("--amount", default="", help="money amount such as 12.34 or $1,234.56")
    pay.add_argument("--method", required=True, choices=["card", "transfer", "cash", "other"])
    pay.add_argument("--date", required=True)
    pay.add_argument("--reference", default="")

    late = invoice.add_parser("late-fee", help="invoice the late fee on an overdue invoice")
    late.add_argument("id", type=int)
    late.add_argument("--monthly-basis-points", type=int, default=150)
    late.add_argument("--grace-days", type=int, default=5)
    split = invoice.add_parser("split", help="split a draft invoice across customers")
    split.add_argument("id", type=int)
    split.add_argument("--customer-id", type=int, action="append", required=True)
    split.add_argument("--weight", type=int, action="append", required=True)
    split.add_argument("--due", required=True)

    meter = _actions(_sub(commands, "meter", "utility meters"))
    record = meter.add_parser("record", help="record a meter reading")
    record.add_argument("--berth-id", type=int, required=True)
    record.add_argument("--utility", required=True, choices=["electricity", "water"])
    record.add_argument("--reading", type=int, required=True)
    record.add_argument("--date", required=True)

    work = _actions(_sub(commands, "work", "maintenance work orders"))
    create = work.add_parser("create", help="create a work order")
    create.add_argument("--title", required=True)
    create.add_argument("--berth-id", type=int, default=0)
    create.add_argument("--vessel-id", type=int, default=0)
    create.add_argument("--description", default="")
    create.add_argument("--priority", default="normal")
    create.add_argument("--assignee", default="")
    create.add_argument("--due", default="")
    create.add_argument("--estimated-cents", type=int, default=0)
    create.add_argument("--recurrence-days", type=int, default=0)
    work.add_parser("queue", help="open work in urgency order")
    work.add_parser("sla", help="work orders breaching their SLA")
    work.add_parser("recurring", help="recurring work now due")
    show = work.add_parser("show", help="show one work order")
    show.add_argument("id", type=int)
    for name in ("start", "block", "reopen", "done", "cancel"):
        item = work.add_parser(name, help=f"mark work order {name}")
        item.add_argument("id", type=int)
        item.add_argument("--actual-cents", type=int, default=-1)

    waitlist = _actions(_sub(commands, "waitlist", "waitlist"))
    join = waitlist.add_parser("join", help="join the waitlist")
    join.add_argument("--vessel-id", type=int, required=True)
    join.add_argument("--start", required=True)
    join.add_argument("--end", required=True)
    join.add_argument("--power", action="store_true")
    join.add_argument("--water", action="store_true")
    matches = waitlist.add_parser("matches", help="berths matching an entry")
    matches.add_argument("id", type=int)

    report = _actions(_sub(commands, "report", "reports"))
    occupancy = report.add_parser("occupancy", help="berth occupancy for a window")
    occupancy.add_argument("--start", required=True)
    occupancy.add_argument("--end", required=True)
    report.add_parser("arrears", help="unpaid balances by age")
    report.add_parser("revenue", help="paid revenue by month")
    customers = report.add_parser("customers", help="top customers and collection rate")
    customers.add_argument("--limit", type=int, default=5)

    export = _sub(commands, "export", "export all data as JSON")
    export.add_argument("--out", default="")
    import_cmd = _sub(commands, "import", "import an export into an empty database")
    import_cmd.add_argument("file")
    backup = _sub(commands, "backup", "back up the database")
    backup.add_argument("destination")
    restore = _sub(commands, "restore", "restore a backup to a new path")
    restore.add_argument("source")
    restore.add_argument("destination")

    audit = _actions(_sub(commands, "audit", "audit trail"))
    listing = audit.add_parser("list", help="recent audit entries")
    listing.add_argument("--entity", default="")
    listing.add_argument("--limit", type=int, default=100)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    logger = logging.getLogger("moorwise.cli")
    read_only = args.command in {"doctor", "export", "report", "audit"} or args.action in {
        "list",
        "show",
        "queue",
        "sla",
        "recurring",
        "matches",
        "availability",
    }
    try:
        conn = connect(args.db, read_only=read_only)
        try:
            payload = dispatch(conn, args.actor, args)
            logger.info("command=%s action=%s outcome=ok", args.command, args.action)
        finally:
            conn.close()
    except MoorwiseError as exc:
        logger.info("command=%s action=%s outcome=%s", args.command, args.action, exc.code)
        if args.json:
            print(render_json(exc.as_dict()), file=sys.stderr)
        else:
            print(f"error [{exc.code}]: {exc.message}", file=sys.stderr)
        return exc.exit_status
    except sqlite3.Error as exc:
        # Constraint and integrity failures are unusable input, not crashes:
        # they leave through the same typed contract as validation errors.
        logger.info("command=%s action=%s outcome=db_error", args.command, args.action)
        if args.json:
            print(
                render_json({"error": "db_error", "message": str(exc)}),
                file=sys.stderr,
            )
        else:
            print(f"error [db_error]: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"error [io_error]: {exc}", file=sys.stderr)
        return 2
    print(render_json(payload) if args.json else render_text(payload))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
