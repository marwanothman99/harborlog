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

from moorwise import __version__, actors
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


def _id_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("id", type=int)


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
    _id_argument(show)
    status = customer.add_parser("status", help="set customer status")
    _id_argument(status)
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
    _id_argument(show)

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
    _id_argument(show)
    status = berth.add_parser("status", help="set berth status")
    _id_argument(status)
    status.add_argument("status", choices=["available", "maintenance", "closed"])
    availability = berth.add_parser("availability", help="first free window on a berth")
    _id_argument(availability)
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
    _id_argument(show)
    for name in ("check-in", "check-out", "cancel", "no-show"):
        item = reservation.add_parser(name, help=f"mark reservation {name}")
        _id_argument(item)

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
    _id_argument(show)
    for name in ("activate", "end", "terminate"):
        item = contract.add_parser(name, help=f"{name} a contract")
        _id_argument(item)
    bill = contract.add_parser("invoice", help="invoice one contract period")
    _id_argument(bill)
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
    _id_argument(show)
    issue = invoice.add_parser("issue", help="issue a draft invoice")
    _id_argument(issue)
    issue.add_argument("--date", required=True)
    void = invoice.add_parser("void", help="void an invoice")
    _id_argument(void)
    void.add_argument("--reason", required=True)
    pay = invoice.add_parser("pay", help="record a payment")
    _id_argument(pay)
    pay.add_argument("--amount-cents", type=int, default=0)
    pay.add_argument("--amount", default="", help="money amount such as 12.34 or $1,234.56")
    pay.add_argument("--method", required=True, choices=["card", "transfer", "cash", "other"])
    pay.add_argument("--date", required=True)
    pay.add_argument("--reference", default="")

    late = invoice.add_parser("late-fee", help="invoice the late fee on an overdue invoice")
    _id_argument(late)
    late.add_argument("--monthly-basis-points", type=int, default=150)
    late.add_argument("--grace-days", type=int, default=5)
    split = invoice.add_parser("split", help="split a draft invoice across customers")
    _id_argument(split)
    split.add_argument("--customer-id", type=int, action="append", required=True)
    split.add_argument("--weight", type=int, action="append", required=True)
    split.add_argument("--due", required=True)

    meter = _actions(_sub(commands, "meter", "utility meters"))
    bill = meter.add_parser("bill", help="invoice unbilled utility consumption")
    bill.add_argument("--berth-id", type=int, required=True)
    bill.add_argument("--customer-id", type=int, required=True)
    bill.add_argument("--due", required=True)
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
    _id_argument(show)
    for name in ("start", "block", "reopen", "done", "cancel"):
        item = work.add_parser(name, help=f"mark work order {name}")
        _id_argument(item)
        item.add_argument("--actual-cents", type=int, default=-1)

    waitlist = _actions(_sub(commands, "waitlist", "waitlist"))
    join = waitlist.add_parser("join", help="join the waitlist")
    join.add_argument("--vessel-id", type=int, required=True)
    join.add_argument("--start", required=True)
    join.add_argument("--end", required=True)
    join.add_argument("--power", action="store_true")
    join.add_argument("--water", action="store_true")
    matches = waitlist.add_parser("matches", help="berths matching an entry")
    _id_argument(matches)
    for name in ("offer", "place", "withdraw"):
        item = waitlist.add_parser(name, help=f"mark waitlist entry {name}")
        _id_argument(item)

    fuel = _actions(_sub(commands, "fuel", "fuel dock"))
    tank = fuel.add_parser("tank-add", help="add a fuel tank")
    tank.add_argument("--code", required=True)
    tank.add_argument("--fuel-type", required=True, choices=["diesel", "petrol"])
    tank.add_argument("--capacity-litres", type=int, required=True)
    tank.add_argument("--reorder-litres", type=int, default=0)
    tank.add_argument("--initial-litres", type=int, default=0)
    fuel.add_parser("tank-list", help="list fuel tanks")
    fuel.add_parser("status", help="tank levels and low-stock flags")
    deliver = fuel.add_parser("deliver", help="record a fuel delivery")
    deliver.add_argument("--tank-id", type=int, required=True)
    deliver.add_argument("--litres", type=int, required=True)
    deliver.add_argument("--unit-cost-cents", type=int, required=True)
    deliver.add_argument("--supplier", required=True)
    deliver.add_argument("--date", required=True)
    sell = fuel.add_parser("sell", help="record a fuel sale")
    sell.add_argument("--tank-id", type=int, required=True)
    sell.add_argument("--vessel-id", type=int, default=0)
    sell.add_argument("--litres", type=int, required=True)
    sell.add_argument("--unit-cents", type=int, required=True)
    sell.add_argument("--date", required=True)
    invoice_sale = fuel.add_parser("invoice-sale", help="invoice a fuel sale")
    _id_argument(invoice_sale)
    invoice_sale.add_argument("--due", required=True)
    fuel.add_parser("report", help="fuel sales by type and month")

    yard = _actions(_sub(commands, "yard", "haul-out yard"))
    space = yard.add_parser("space-add", help="add a yard space")
    space.add_argument("--code", required=True)
    space.add_argument("--length-cm", type=int, required=True)
    space.add_argument("--beam-cm", type=int, required=True)
    yard.add_parser("space-list", help="list yard spaces")
    space_status = yard.add_parser("space-status", help="set yard space status")
    _id_argument(space_status)
    space_status.add_argument("status", choices=["available", "maintenance", "closed"])
    schedule = yard.add_parser("schedule", help="schedule a haul-out")
    schedule.add_argument("--vessel-id", type=int, required=True)
    schedule.add_argument("--space-id", type=int, required=True)
    schedule.add_argument("--lift", required=True)
    schedule.add_argument("--launch", default="")
    schedule.add_argument("--daily-cents", type=int, required=True)
    yard.add_parser("list", help="list haul-outs")
    show_haul = yard.add_parser("show", help="show one haul-out")
    _id_argument(show_haul)
    for name in ("lift", "launch", "cancel"):
        item = yard.add_parser(name, help=f"{name} a haul-out")
        _id_argument(item)
        item.add_argument("--date", default="")
    invoice_haul = yard.add_parser("invoice", help="invoice a launched haul-out")
    _id_argument(invoice_haul)
    invoice_haul.add_argument("--due", required=True)
    yard.add_parser("report", help="yard occupancy now")

    crew = _actions(_sub(commands, "crew", "staff and shifts"))
    staff = crew.add_parser("staff-add", help="add a staff member")
    staff.add_argument("--name", required=True)
    staff.add_argument("--email", required=True)
    staff.add_argument(
        "--role",
        required=True,
        choices=["dockhand", "mechanic", "fuel_attendant", "manager", "cleaner"],
    )
    staff.add_argument("--hourly-cents", type=int, required=True)
    crew.add_parser("staff-list", help="list staff")
    staff_status = crew.add_parser("staff-status", help="set staff status")
    _id_argument(staff_status)
    staff_status.add_argument("status", choices=["active", "inactive"])
    shift = crew.add_parser("shift", help="schedule a shift")
    shift.add_argument("--staff-id", type=int, required=True)
    shift.add_argument("--starts", required=True, help="YYYY-MM-DDTHH:MM")
    shift.add_argument("--ends", required=True, help="YYYY-MM-DDTHH:MM")
    crew.add_parser("shift-list", help="list shifts")
    for name in ("complete", "cancel-shift"):
        item = crew.add_parser(name, help=f"{name} a shift")
        _id_argument(item)
    weekly = crew.add_parser("weekly", help="minutes rostered in a week")
    weekly.add_argument("--week-start", required=True)
    payroll = crew.add_parser("payroll", help="pay for completed shifts")
    payroll.add_argument("--start", required=True, help="YYYY-MM-DDTHH:MM")
    payroll.add_argument("--end", required=True, help="YYYY-MM-DDTHH:MM")

    csv_cmd = _actions(_sub(commands, "csv", "CSV import and export"))
    for name in ("export-customers", "export-berths"):
        item = csv_cmd.add_parser(name, help=f"{name.replace('-', ' ')} as CSV")
        item.add_argument("--out", default="")
    for name in ("import-customers", "import-berths"):
        item = csv_cmd.add_parser(name, help=f"{name.replace('-', ' ')} from CSV")
        item.add_argument("file")

    event = _actions(_sub(commands, "event", "venue events"))
    venue = event.add_parser("venue-add", help="add a venue")
    venue.add_argument("--code", required=True)
    venue.add_argument("--name", required=True)
    venue.add_argument("--capacity", type=int, required=True)
    venue.add_argument("--hourly-cents", type=int, required=True)
    event.add_parser("venue-list", help="list venues")
    venue_status = event.add_parser("venue-status", help="set venue status")
    _id_argument(venue_status)
    venue_status.add_argument("status", choices=["available", "maintenance", "closed"])
    book = event.add_parser("book", help="book an event")
    book.add_argument("--venue-id", type=int, required=True)
    book.add_argument("--customer-id", type=int, required=True)
    book.add_argument("--title", required=True)
    book.add_argument("--starts", required=True, help="YYYY-MM-DDTHH:MM")
    book.add_argument("--ends", required=True, help="YYYY-MM-DDTHH:MM")
    book.add_argument("--guests", type=int, required=True)
    event.add_parser("list", help="list events")
    show_event = event.add_parser("show", help="show one event")
    _id_argument(show_event)
    for name in ("cancel", "complete"):
        item = event.add_parser(name, help=f"{name} an event")
        _id_argument(item)
    invoice_event = event.add_parser("invoice", help="invoice a completed event")
    _id_argument(invoice_event)
    invoice_event.add_argument("--due", required=True)
    event.add_parser("report", help="event counts and revenue")

    access = _actions(_sub(commands, "pass", "guest and vehicle passes"))
    issue = access.add_parser("issue", help="issue a pass")
    issue.add_argument("--customer-id", type=int, required=True)
    issue.add_argument("--holder", required=True)
    issue.add_argument("--kind", required=True, choices=["guest", "vehicle"])
    issue.add_argument("--plate", default="")
    issue.add_argument("--from", dest="valid_from", required=True)
    issue.add_argument("--to", dest="valid_to", required=True)
    access.add_parser("list", help="list passes")
    show_pass = access.add_parser("show", help="show one pass")
    _id_argument(show_pass)
    revoke = access.add_parser("revoke", help="revoke a pass")
    _id_argument(revoke)
    check = access.add_parser("check", help="check a pass on a date")
    _id_argument(check)
    check.add_argument("--date", required=True)
    access.add_parser("report", help="passes active today and expiring")

    tariff = _actions(_sub(commands, "tariff", "seasonal rates"))
    rate = tariff.add_parser("add", help="add a seasonal rate")
    rate.add_argument("--name", required=True)
    rate.add_argument("--starts", required=True)
    rate.add_argument("--ends", required=True)
    rate.add_argument("--multiplier-basis-points", type=int, required=True)
    tariff.add_parser("list", help="list seasonal rates")
    delete = tariff.add_parser("delete", help="delete a seasonal rate")
    _id_argument(delete)
    quote = tariff.add_parser("quote", help="quote a stay with seasonal rates")
    quote.add_argument("--nightly-cents", type=int, required=True)
    quote.add_argument("--start", required=True)
    quote.add_argument("--end", required=True)

    locker = _actions(_sub(commands, "locker", "lockers and racks"))
    add_locker = locker.add_parser("add", help="add a locker or rack")
    add_locker.add_argument("--code", required=True)
    add_locker.add_argument(
        "--kind", required=True, choices=["locker", "dinghy_rack", "trailer_bay"]
    )
    add_locker.add_argument("--size", required=True)
    add_locker.add_argument("--monthly-cents", type=int, required=True)
    locker.add_parser("list", help="list lockers")
    locker_status = locker.add_parser("status", help="set locker status")
    _id_argument(locker_status)
    locker_status.add_argument("status", choices=["available", "maintenance", "closed"])
    rent = locker.add_parser("rent", help="rent a locker")
    rent.add_argument("--locker-id", type=int, required=True)
    rent.add_argument("--customer-id", type=int, required=True)
    rent.add_argument("--starts", required=True)
    rent.add_argument("--ends", required=True)
    locker.add_parser("rentals", help="list rentals")
    for name in ("end", "cancel"):
        item = locker.add_parser(name, help=f"{name} a rental")
        _id_argument(item)
    bill_locker = locker.add_parser("invoice", help="invoice rental months")
    _id_argument(bill_locker)
    bill_locker.add_argument("--months", type=int, required=True)
    bill_locker.add_argument("--due", required=True)
    locker.add_parser("report", help="locker occupancy and recurring revenue")

    service = _actions(_sub(commands, "service", "marina services"))
    book_service = service.add_parser("book", help="book a service")
    book_service.add_argument(
        "--kind",
        required=True,
        choices=["pump_out", "laundry", "battery_charge", "crane_lift"],
    )
    book_service.add_argument("--customer-id", type=int, required=True)
    book_service.add_argument("--vessel-id", type=int, default=0)
    book_service.add_argument("--at", required=True, help="YYYY-MM-DDTHH:MM")
    book_service.add_argument("--units", type=int, default=1)
    book_service.add_argument("--unit-cents", type=int, default=0)
    service.add_parser("list", help="list service bookings")
    show_service = service.add_parser("show", help="show one service booking")
    _id_argument(show_service)
    for name in ("done", "cancel"):
        item = service.add_parser(name, help=f"mark service {name}")
        _id_argument(item)
    invoice_service = service.add_parser("invoice", help="invoice a done service")
    _id_argument(invoice_service)
    invoice_service.add_argument("--due", required=True)
    service.add_parser("report", help="service revenue by kind")

    mooring = _actions(_sub(commands, "mooring", "mooring field"))
    add_mooring = mooring.add_parser("add", help="add a mooring")
    add_mooring.add_argument("--code", required=True)
    add_mooring.add_argument("--max-length-cm", type=int, required=True)
    add_mooring.add_argument("--max-weight-kg", type=int, required=True)
    add_mooring.add_argument("--nightly-cents", type=int, required=True)
    add_mooring.add_argument("--inspected", default="")
    mooring.add_parser("list", help="list moorings")
    inspect = mooring.add_parser("inspect", help="record an inspection")
    _id_argument(inspect)
    inspect.add_argument("--date", required=True)
    mooring_status = mooring.add_parser("status", help="set mooring status")
    _id_argument(mooring_status)
    mooring_status.add_argument("status", choices=["available", "maintenance", "closed"])
    book_mooring = mooring.add_parser("book", help="book a mooring stay")
    book_mooring.add_argument("--mooring-id", type=int, required=True)
    book_mooring.add_argument("--vessel-id", type=int, required=True)
    book_mooring.add_argument("--weight-kg", type=int, required=True)
    book_mooring.add_argument("--starts", required=True)
    book_mooring.add_argument("--ends", required=True)
    mooring.add_parser("stays", help="list mooring stays")
    for name in ("occupy", "complete", "cancel"):
        item = mooring.add_parser(name, help=f"{name} a stay")
        _id_argument(item)
    mooring.add_parser("report", help="mooring occupancy and inspections due")

    credit = _actions(_sub(commands, "credit", "credit notes"))
    issue = credit.add_parser("issue", help="issue a credit note")
    issue.add_argument("--customer-id", type=int, required=True)
    issue.add_argument("--amount-cents", type=int, required=True)
    issue.add_argument("--reason", required=True)
    issue.add_argument("--invoice-id", type=int, default=0)
    credit.add_parser("list", help="list credit notes")
    show_credit = credit.add_parser("show", help="show one credit note")
    _id_argument(show_credit)
    void = credit.add_parser("void", help="void an open credit note")
    _id_argument(void)
    apply_credit = credit.add_parser("apply", help="apply a credit to an invoice")
    _id_argument(apply_credit)
    apply_credit.add_argument("--invoice-id", type=int, required=True)
    allocate = credit.add_parser("allocate", help="allocate a payment oldest-first")
    allocate.add_argument("--customer-id", type=int, required=True)
    allocate.add_argument("--amount-cents", type=int, required=True)
    allocate.add_argument("--method", required=True, choices=["card", "transfer", "cash", "other"])
    allocate.add_argument("--date", required=True)
    credit.add_parser("report", help="open credit by customer")

    winter = _actions(_sub(commands, "winter", "winter storage"))
    add_winter = winter.add_parser("space-add", help="add a winter space")
    add_winter.add_argument("--code", required=True)
    add_winter.add_argument("--max-length-cm", type=int, required=True)
    add_winter.add_argument("--max-beam-cm", type=int, required=True)
    add_winter.add_argument("--monthly-cents", type=int, required=True)
    add_winter.add_argument("--indoor", action="store_true")
    winter.add_parser("space-list", help="list winter spaces")
    winter_status = winter.add_parser("space-status", help="set space status")
    _id_argument(winter_status)
    winter_status.add_argument("status", choices=["available", "maintenance", "closed"])
    book_winter = winter.add_parser("book", help="book winter storage")
    book_winter.add_argument("--space-id", type=int, required=True)
    book_winter.add_argument("--vessel-id", type=int, required=True)
    book_winter.add_argument("--starts", required=True)
    book_winter.add_argument("--ends", required=True)
    winter.add_parser("bookings", help="list winter bookings")
    for name in ("store", "launch", "cancel"):
        item = winter.add_parser(name, help=f"{name} a winter booking")
        _id_argument(item)
    bill_winter = winter.add_parser("invoice", help="invoice booking months")
    _id_argument(bill_winter)
    bill_winter.add_argument("--months", type=int, required=True)
    bill_winter.add_argument("--due", required=True)
    winter.add_parser("report", help="winter occupancy and revenue")

    regatta = _actions(_sub(commands, "regatta", "regattas"))
    add_regatta = regatta.add_parser("create", help="create a regatta")
    add_regatta.add_argument("--name", required=True)
    add_regatta.add_argument("--date", required=True)
    add_regatta.add_argument("--entry-fee-cents", type=int, required=True)
    add_regatta.add_argument("--max-entries", type=int, required=True)
    regatta.add_parser("list", help="list regattas")
    for name in ("close", "finish", "cancel"):
        item = regatta.add_parser(name, help=f"{name} a regatta")
        _id_argument(item)
    enter = regatta.add_parser("enter", help="enter a vessel")
    enter.add_argument("--regatta-id", type=int, required=True)
    enter.add_argument("--vessel-id", type=int, required=True)
    enter.add_argument("--sail-number", required=True)
    entries = regatta.add_parser("entries", help="list entries")
    entries.add_argument("--regatta-id", type=int, default=0)
    withdraw = regatta.add_parser("withdraw", help="withdraw an entry")
    _id_argument(withdraw)
    result = regatta.add_parser("result", help="record a finish time")
    _id_argument(result)
    result.add_argument("--seconds", type=int, required=True)
    dnf = regatta.add_parser("dnf", help="mark did-not-finish")
    _id_argument(dnf)
    bill_entry = regatta.add_parser("invoice", help="invoice an entry fee")
    _id_argument(bill_entry)
    bill_entry.add_argument("--due", required=True)
    results = regatta.add_parser("results", help="regatta results")
    results.add_argument("--regatta-id", type=int, required=True)
    regatta.add_parser("report", help="regatta entries and fees")

    deposit = _actions(_sub(commands, "deposit", "security deposits"))
    hold = deposit.add_parser("hold", help="hold a deposit")
    hold.add_argument("--customer-id", type=int, required=True)
    hold.add_argument("--source", required=True, choices=["contract", "reservation", "other"])
    hold.add_argument("--source-id", type=int, default=0)
    hold.add_argument("--amount-cents", type=int, required=True)
    deposit.add_parser("list", help="list deposits")
    show_deposit = deposit.add_parser("show", help="show one deposit")
    _id_argument(show_deposit)
    give_back = deposit.add_parser("return", help="return part of a deposit")
    _id_argument(give_back)
    give_back.add_argument("--amount-cents", type=int, required=True)
    forfeit = deposit.add_parser("forfeit", help="forfeit part of a deposit")
    _id_argument(forfeit)
    forfeit.add_argument("--amount-cents", type=int, required=True)
    forfeit.add_argument("--reason", required=True)
    apply_deposit = deposit.add_parser("apply", help="apply deposit to invoice")
    _id_argument(apply_deposit)
    apply_deposit.add_argument("--invoice-id", type=int, required=True)
    apply_deposit.add_argument("--amount-cents", type=int, required=True)
    deposit.add_parser("report", help="held deposits by customer")

    dunning = _actions(_sub(commands, "dunning", "overdue reminders"))
    dunning.add_parser("candidates", help="invoices due a reminder")
    dunning.add_parser("run", help="send due reminders")
    dunning.add_parser("list", help="list sent notices")
    dunning.add_parser("report", help="notices by stage")

    stack = _actions(_sub(commands, "stack", "dry-stack storage"))
    add_slot = stack.add_parser("slot-add", help="add a stack slot")
    add_slot.add_argument("--code", required=True)
    add_slot.add_argument("--level", type=int, required=True)
    add_slot.add_argument("--max-length-cm", type=int, required=True)
    add_slot.add_argument("--max-weight-kg", type=int, required=True)
    add_slot.add_argument("--monthly-cents", type=int, required=True)
    stack.add_parser("slot-list", help="list stack slots")
    slot_status = stack.add_parser("slot-status", help="set slot status")
    _id_argument(slot_status)
    slot_status.add_argument("status", choices=["available", "maintenance", "closed"])
    book_stack = stack.add_parser("book", help="book a slot")
    book_stack.add_argument("--slot-id", type=int, required=True)
    book_stack.add_argument("--vessel-id", type=int, required=True)
    book_stack.add_argument("--weight-kg", type=int, required=True)
    book_stack.add_argument("--starts", required=True)
    book_stack.add_argument("--ends", required=True)
    stack.add_parser("bookings", help="list stack bookings")
    for name in ("store", "launch", "cancel"):
        item = stack.add_parser(name, help=f"{name} a booking")
        _id_argument(item)
    bill_stack = stack.add_parser("invoice", help="invoice booking months")
    _id_argument(bill_stack)
    bill_stack.add_argument("--months", type=int, required=True)
    bill_stack.add_argument("--due", required=True)
    move = stack.add_parser("move", help="record a forklift move")
    move.add_argument("--booking-id", type=int, required=True)
    move.add_argument("--at", required=True)
    move.add_argument("--direction", required=True, choices=["in", "out"])
    stack.add_parser("moves", help="list moves")
    stack.add_parser("report", help="stack occupancy by level")

    document = _actions(_sub(commands, "document", "documents"))
    add_doc = document.add_parser("add", help="add a document")
    add_doc.add_argument("--owner-kind", required=True, choices=["customer", "vessel"])
    add_doc.add_argument("--owner-id", type=int, required=True)
    add_doc.add_argument(
        "--kind",
        required=True,
        choices=["insurance", "registration", "survey", "license", "other"],
    )
    add_doc.add_argument("--reference", required=True)
    add_doc.add_argument("--issued", required=True)
    add_doc.add_argument("--expires", required=True)
    document.add_parser("list", help="list documents")
    show_doc = document.add_parser("show", help="show one document")
    _id_argument(show_doc)
    void_doc = document.add_parser("void", help="void a document")
    _id_argument(void_doc)
    document.add_parser("expiring", help="documents expiring soon")
    document.add_parser("expired", help="expired documents")
    compliance = document.add_parser("compliance", help="vessel compliance")
    compliance.add_argument("--vessel-id", type=int, required=True)
    document.add_parser("report", help="documents by kind")

    limit = _actions(_sub(commands, "credit-limit", "credit limits"))
    set_limit = limit.add_parser("set", help="set a credit limit")
    set_limit.add_argument("--customer-id", type=int, required=True)
    set_limit.add_argument("--limit-cents", type=int, required=True)
    show_limit = limit.add_parser("show", help="show a credit limit")
    show_limit.add_argument("--customer-id", type=int, required=True)
    hold_limit = limit.add_parser("hold", help="place a credit hold")
    hold_limit.add_argument("--customer-id", type=int, required=True)
    hold_limit.add_argument("--reason", required=True)
    release = limit.add_parser("release", help="release a credit hold")
    release.add_argument("--customer-id", type=int, required=True)
    check = limit.add_parser("check", help="check credit headroom")
    check.add_argument("--customer-id", type=int, required=True)
    check.add_argument("--additional-cents", type=int, default=0)
    limit.add_parser("report", help="exposure by customer")

    pedestal = _actions(_sub(commands, "pedestal", "shore power"))
    add_pedestal = pedestal.add_parser("add", help="add a pedestal")
    add_pedestal.add_argument("--code", required=True)
    add_pedestal.add_argument("--amps", type=int, required=True, choices=[16, 32, 63])
    add_pedestal.add_argument("--berth-id", type=int, default=0)
    pedestal.add_parser("list", help="list pedestals")
    pedestal_status = pedestal.add_parser("status", help="set pedestal status")
    _id_argument(pedestal_status)
    pedestal_status.add_argument("status", choices=["available", "maintenance", "closed"])
    assign = pedestal.add_parser("assign", help="assign a pedestal")
    assign.add_argument("--pedestal-id", type=int, required=True)
    assign.add_argument("--vessel-id", type=int, required=True)
    assign.add_argument("--vessel-amps", type=int, required=True)
    assign.add_argument("--starts", required=True)
    assign.add_argument("--ends", required=True)
    assign.add_argument("--daily-cents", type=int, required=True)
    pedestal.add_parser("assignments", help="list assignments")
    for name in ("end", "cancel"):
        item = pedestal.add_parser(name, help=f"{name} an assignment")
        _id_argument(item)
    bill_pedestal = pedestal.add_parser("invoice", help="invoice an assignment")
    _id_argument(bill_pedestal)
    bill_pedestal.add_argument("--due", required=True)
    pedestal.add_parser("report", help="pedestal utilisation")

    brokerage = _actions(_sub(commands, "brokerage", "boat brokerage"))
    listing = brokerage.add_parser("list-vessel", help="list a vessel for sale")
    listing.add_argument("--vessel-id", type=int, required=True)
    listing.add_argument("--asking-cents", type=int, required=True)
    listing.add_argument("--commission-basis-points", type=int, required=True)
    brokerage.add_parser("listings", help="list listings")
    show_listing = brokerage.add_parser("show", help="show one listing")
    _id_argument(show_listing)
    withdraw_listing = brokerage.add_parser("withdraw", help="withdraw a listing")
    _id_argument(withdraw_listing)
    offer = brokerage.add_parser("offer", help="make an offer")
    offer.add_argument("--listing-id", type=int, required=True)
    offer.add_argument("--buyer-id", type=int, required=True)
    offer.add_argument("--amount-cents", type=int, required=True)
    brokerage.add_parser("offers", help="list offers")
    for name in ("accept", "reject", "withdraw-offer"):
        item = brokerage.add_parser(name, help=f"{name} an offer")
        _id_argument(item)
    sale = brokerage.add_parser("sell", help="complete a sale")
    _id_argument(sale)
    sale.add_argument("--sale-cents", type=int, required=True)
    sale.add_argument("--due", required=True)
    brokerage.add_parser("report", help="brokerage report")

    plan = _actions(_sub(commands, "plan", "service plans"))
    add_plan = plan.add_parser("create", help="create a service plan")
    add_plan.add_argument("--vessel-id", type=int, required=True)
    add_plan.add_argument("--name", required=True)
    add_plan.add_argument("--interval-days", type=int, required=True)
    add_plan.add_argument("--price-cents", type=int, required=True)
    add_plan.add_argument("--starts", required=True)
    plan.add_parser("list", help="list plans")
    for name in ("pause", "resume", "cancel"):
        item = plan.add_parser(name, help=f"{name} a plan")
        _id_argument(item)
    generate = plan.add_parser("generate", help="generate due visits")
    generate.add_argument("--horizon", required=True)
    plan.add_parser("visits", help="list visits")
    plan.add_parser("due", help="visits due now")
    complete = plan.add_parser("complete", help="complete a visit")
    _id_argument(complete)
    complete.add_argument("--date", required=True)
    skip = plan.add_parser("skip", help="skip a visit")
    _id_argument(skip)
    bill_visit = plan.add_parser("invoice", help="invoice a visit")
    _id_argument(bill_visit)
    bill_visit.add_argument("--due", required=True)
    plan.add_parser("report", help="service plan report")

    waste = _actions(_sub(commands, "waste", "waste log"))
    add_container = waste.add_parser("container-add", help="add a container")
    add_container.add_argument("--code", required=True)
    add_container.add_argument(
        "--kind",
        required=True,
        choices=["oil", "fuel", "paint", "battery", "sewage", "general"],
    )
    add_container.add_argument("--capacity-litres", type=int, required=True)
    waste.add_parser("containers", help="list containers")
    waste.add_parser("status", help="container levels")
    deposit_waste = waste.add_parser("deposit", help="record a deposit")
    deposit_waste.add_argument("--container-id", type=int, required=True)
    deposit_waste.add_argument("--litres", type=int, required=True)
    deposit_waste.add_argument("--date", required=True)
    deposit_waste.add_argument("--vessel-id", type=int, default=0)
    waste.add_parser("deposits", help="list deposits")
    collect = waste.add_parser("collect", help="record a collection")
    collect.add_argument("--container-id", type=int, required=True)
    collect.add_argument("--litres", type=int, required=True)
    collect.add_argument("--collector", required=True)
    collect.add_argument("--date", required=True)
    collect.add_argument("--manifest", required=True)
    waste.add_parser("collections", help="list collections")
    remove = waste.add_parser("remove", help="remove an empty container")
    _id_argument(remove)
    waste.add_parser("report", help="waste report")

    key = _actions(_sub(commands, "key", "keys and fobs"))
    add_key = key.add_parser("add", help="add a key")
    add_key.add_argument("--code", required=True)
    add_key.add_argument("--kind", required=True, choices=["fob", "key", "card"])
    key.add_parser("list", help="list keys")
    issue = key.add_parser("issue", help="issue a key")
    issue.add_argument("--key-id", type=int, required=True)
    issue.add_argument("--customer-id", type=int, required=True)
    issue.add_argument("--issued", required=True)
    issue.add_argument("--due", required=True)
    issue.add_argument("--deposit-cents", type=int, default=0)
    key.add_parser("issues", help="list key issues")
    give_back = key.add_parser("return", help="return a key")
    _id_argument(give_back)
    lost = key.add_parser("lost", help="mark a key lost")
    _id_argument(lost)
    retire = key.add_parser("retire", help="retire a key")
    _id_argument(retire)
    key.add_parser("overdue", help="overdue key issues")
    key.add_parser("report", help="keys report")

    charter = _actions(_sub(commands, "charter", "charter fleet"))
    add_boat = charter.add_parser("boat-add", help="add a charter boat")
    add_boat.add_argument("--vessel-id", type=int, required=True)
    add_boat.add_argument("--hourly-cents", type=int, required=True)
    add_boat.add_argument("--max-guests", type=int, required=True)
    add_boat.add_argument("--captain-required", action="store_true")
    charter.add_parser("boats", help="list charter boats")
    boat_status = charter.add_parser("boat-status", help="set boat status")
    _id_argument(boat_status)
    boat_status.add_argument("status", choices=["available", "maintenance", "retired"])
    book_charter = charter.add_parser("book", help="book a charter")
    book_charter.add_argument("--boat-id", type=int, required=True)
    book_charter.add_argument("--customer-id", type=int, required=True)
    book_charter.add_argument("--starts", required=True)
    book_charter.add_argument("--ends", required=True)
    book_charter.add_argument("--guests", type=int, required=True)
    book_charter.add_argument("--captain", default="")
    charter.add_parser("bookings", help="list charter bookings")
    for name in ("complete", "cancel"):
        item = charter.add_parser(name, help=f"{name} a charter")
        _id_argument(item)
    bill_charter = charter.add_parser("invoice", help="invoice a charter")
    _id_argument(bill_charter)
    bill_charter.add_argument("--due", required=True)
    charter.add_parser("report", help="charter report")

    sublet = _actions(_sub(commands, "sublet", "slip subletting"))
    request = sublet.add_parser("request", help="request a sublet")
    request.add_argument("--contract-id", type=int, required=True)
    request.add_argument("--subtenant-id", type=int, required=True)
    request.add_argument("--vessel-id", type=int, required=True)
    request.add_argument("--starts", required=True)
    request.add_argument("--ends", required=True)
    request.add_argument("--monthly-cents", type=int, required=True)
    request.add_argument("--marina-fee-basis-points", type=int, default=1000)
    sublet.add_parser("list", help="list sublets")
    show_sublet = sublet.add_parser("show", help="show one sublet")
    _id_argument(show_sublet)
    for name in ("approve", "reject", "activate", "end", "cancel"):
        item = sublet.add_parser(name, help=f"{name} a sublet")
        _id_argument(item)
    bill_sublet = sublet.add_parser("invoice", help="invoice sublet months")
    _id_argument(bill_sublet)
    bill_sublet.add_argument("--months", type=int, required=True)
    bill_sublet.add_argument("--due", required=True)
    sublet.add_parser("report", help="sublet report")

    storm = _actions(_sub(commands, "storm", "storm preparation"))
    add_storm = storm.add_parser("event", help="create a storm event")
    add_storm.add_argument("--name", required=True)
    add_storm.add_argument("--landfall", required=True)
    add_storm.add_argument("--category", type=int, required=True)
    storm.add_parser("events", help="list storm events")
    for name in ("warning", "passed", "cancel"):
        item = storm.add_parser(name, help=f"mark event {name}")
        _id_argument(item)
    generate = storm.add_parser("generate", help="generate vessel actions")
    generate.add_argument("--event-id", type=int, required=True)
    storm.add_parser("actions", help="list storm actions")
    for name in ("done", "skip"):
        item = storm.add_parser(name, help=f"mark action {name}")
        _id_argument(item)
    readiness = storm.add_parser("readiness", help="storm readiness")
    readiness.add_argument("--event-id", type=int, required=True)
    storm.add_parser("report", help="storm report")

    membership = _actions(_sub(commands, "membership", "club memberships"))
    add_tier = membership.add_parser("tier-add", help="add a tier")
    add_tier.add_argument("--code", required=True)
    add_tier.add_argument("--name", required=True)
    add_tier.add_argument("--annual-cents", type=int, required=True)
    add_tier.add_argument("--discount-basis-points", type=int, default=0)
    add_tier.add_argument("--guest-passes", type=int, default=0)
    membership.add_parser("tiers", help="list tiers")
    join = membership.add_parser("join", help="join a membership")
    join.add_argument("--customer-id", type=int, required=True)
    join.add_argument("--tier-id", type=int, required=True)
    join.add_argument("--starts", required=True)
    membership.add_parser("list", help="list memberships")
    for name in ("renew", "cancel", "guest-pass"):
        item = membership.add_parser(name, help=f"{name} a membership")
        _id_argument(item)
    membership.add_parser("expire", help="expire ended memberships")
    discount = membership.add_parser("discount", help="member discount")
    discount.add_argument("--customer-id", type=int, required=True)
    discount.add_argument("--amount-cents", type=int, required=True)
    membership.add_parser("report", help="membership report")

    bank = _actions(_sub(commands, "bank", "bank reconciliation"))
    add_line = bank.add_parser("add-line", help="add a statement line")
    add_line.add_argument("--date", required=True)
    add_line.add_argument("--description", required=True)
    add_line.add_argument("--amount-cents", type=int, required=True)
    add_line.add_argument("--reference", default="")
    bank.add_parser("lines", help="list statement lines")
    bank.add_parser("auto-match", help="match lines to payments")
    match = bank.add_parser("match", help="match one line manually")
    _id_argument(match)
    match.add_argument("--payment-id", type=int, required=True)
    ignore = bank.add_parser("ignore", help="ignore a line")
    _id_argument(ignore)
    bank.add_parser("report", help="reconciliation report")

    incident = _actions(_sub(commands, "incident", "security incidents"))
    report_incident = incident.add_parser("report-new", help="report an incident")
    report_incident.add_argument(
        "--kind",
        required=True,
        choices=["theft", "damage", "safety", "pollution", "trespass", "other"],
    )
    report_incident.add_argument(
        "--severity",
        required=True,
        choices=["low", "medium", "high", "critical"],
    )
    report_incident.add_argument("--title", required=True)
    report_incident.add_argument("--berth-id", type=int, default=0)
    report_incident.add_argument("--vessel-id", type=int, default=0)
    incident.add_parser("list", help="list incidents")
    show_incident = incident.add_parser("show", help="show one incident")
    _id_argument(show_incident)
    note = incident.add_parser("note", help="add a note")
    _id_argument(note)
    note.add_argument("--text", required=True)
    for name in ("investigate", "close"):
        item = incident.add_parser(name, help=f"{name} an incident")
        _id_argument(item)
    resolve = incident.add_parser("resolve", help="resolve an incident")
    _id_argument(resolve)
    resolve.add_argument("--resolution", required=True)
    incident.add_parser("open", help="open incidents by severity")
    incident.add_parser("overdue", help="overdue critical incidents")
    incident.add_parser("report", help="incident report")

    tender = _actions(_sub(commands, "tender", "tender dock"))
    add_spot = tender.add_parser("spot-add", help="add a tender spot")
    add_spot.add_argument("--code", required=True)
    add_spot.add_argument("--max-length-cm", type=int, required=True)
    add_spot.add_argument("--monthly-cents", type=int, required=True)
    tender.add_parser("spots", help="list tender spots")
    spot_status = tender.add_parser("spot-status", help="set spot status")
    _id_argument(spot_status)
    spot_status.add_argument("status", choices=["available", "maintenance", "closed"])
    assign_tender = tender.add_parser("assign", help="assign a tender")
    assign_tender.add_argument("--spot-id", type=int, required=True)
    assign_tender.add_argument("--customer-id", type=int, required=True)
    assign_tender.add_argument("--name", required=True)
    assign_tender.add_argument("--length-cm", type=int, required=True)
    assign_tender.add_argument("--starts", required=True)
    assign_tender.add_argument("--ends", required=True)
    tender.add_parser("assignments", help="list assignments")
    for name in ("end", "cancel"):
        item = tender.add_parser(name, help=f"{name} an assignment")
        _id_argument(item)
    bill_tender = tender.add_parser("invoice", help="invoice assignment months")
    _id_argument(bill_tender)
    bill_tender.add_argument("--months", type=int, required=True)
    bill_tender.add_argument("--due", required=True)
    tender.add_parser("report", help="tender report")

    visitor = _actions(_sub(commands, "visitor", "visiting vessels"))
    register = visitor.add_parser("register", help="register a visitor")
    register.add_argument("--vessel-name", required=True)
    register.add_argument("--registration", required=True)
    register.add_argument("--owner-name", required=True)
    register.add_argument("--length-cm", type=int, required=True)
    register.add_argument("--beam-cm", type=int, required=True)
    register.add_argument("--draft-cm", type=int, required=True)
    register.add_argument("--arrived", required=True)
    register.add_argument("--nightly-cents", type=int, required=True)
    visitor.add_parser("list", help="list visitors")
    show_visitor = visitor.add_parser("show", help="show one visitor")
    _id_argument(show_visitor)
    assign_berth = visitor.add_parser("assign", help="assign a berth")
    _id_argument(assign_berth)
    assign_berth.add_argument("--berth-id", type=int, required=True)
    assign_berth.add_argument("--departs", required=True)
    arrive = visitor.add_parser("arrive", help="mark arrived")
    _id_argument(arrive)
    depart = visitor.add_parser("depart", help="mark departed")
    _id_argument(depart)
    depart.add_argument("--date", required=True)
    cancel_visitor = visitor.add_parser("cancel", help="cancel a visitor")
    _id_argument(cancel_visitor)
    bill_visitor = visitor.add_parser("invoice", help="invoice a visitor")
    _id_argument(bill_visitor)
    bill_visitor.add_argument("--customer-id", type=int, required=True)
    bill_visitor.add_argument("--due", required=True)
    visitor.add_parser("report", help="visitor report")

    actor = _actions(_sub(commands, "actor", "actor registry and roles"))
    register_actor = actor.add_parser("register", help="register an actor")
    register_actor.add_argument("--name", required=True)
    register_actor.add_argument("--role", required=True, choices=["admin", "operator", "viewer"])
    actor.add_parser("list", help="list actors")
    show_actor = actor.add_parser("show", help="show one actor")
    show_actor.add_argument("--name", required=True)
    role = actor.add_parser("role", help="set an actor role")
    role.add_argument("--name", required=True)
    role.add_argument("role", choices=["admin", "operator", "viewer"])
    for name in ("deactivate", "reactivate"):
        item = actor.add_parser(name, help=f"{name} an actor")
        item.add_argument("--name", required=True)
    strict = actor.add_parser("strict", help="toggle strict mode")
    strict.add_argument("state", choices=["on", "off"])
    actor.add_parser("report", help="actor report")

    survey = _actions(_sub(commands, "survey", "condition surveys"))
    add_survey = survey.add_parser("add", help="create a survey")
    add_survey.add_argument("--vessel-id", type=int, required=True)
    add_survey.add_argument("--surveyor", required=True)
    add_survey.add_argument("--date", required=True)
    add_survey.add_argument("--rating", type=int, required=True)
    survey.add_parser("list", help="list surveys")
    show_survey = survey.add_parser("show", help="show one survey")
    _id_argument(show_survey)
    finding = survey.add_parser("finding", help="add a finding")
    _id_argument(finding)
    finding.add_argument(
        "--area",
        required=True,
        choices=["hull", "rigging", "engine", "electrical", "safety", "interior"],
    )
    finding.add_argument(
        "--severity",
        required=True,
        choices=["ok", "minor", "major", "critical"],
    )
    finding.add_argument("--note", required=True)
    finding.add_argument("--estimated-cents", type=int, default=0)
    finalize = survey.add_parser("finalize", help="finalize a survey")
    _id_argument(finalize)
    summary = survey.add_parser("summary", help="survey summary")
    _id_argument(summary)
    latest = survey.add_parser("latest", help="latest final survey")
    latest.add_argument("--vessel-id", type=int, required=True)
    survey.add_parser("report", help="survey report")

    parking = _actions(_sub(commands, "parking", "parking permits"))
    add_zone = parking.add_parser("zone-add", help="add a parking zone")
    add_zone.add_argument("--code", required=True)
    add_zone.add_argument("--capacity", type=int, required=True)
    add_zone.add_argument("--daily-cents", type=int, required=True)
    parking.add_parser("zones", help="list parking zones")
    zone_status = parking.add_parser("zone-status", help="set zone status")
    _id_argument(zone_status)
    zone_status.add_argument("status", choices=["open", "closed"])
    issue = parking.add_parser("issue", help="issue a permit")
    issue.add_argument("--zone-id", type=int, required=True)
    issue.add_argument("--customer-id", type=int, required=True)
    issue.add_argument("--plate", required=True)
    issue.add_argument("--starts", required=True)
    issue.add_argument("--ends", required=True)
    parking.add_parser("permits", help="list permits")
    show_permit = parking.add_parser("show", help="show one permit")
    _id_argument(show_permit)
    for name in ("end", "cancel"):
        item = parking.add_parser(name, help=f"{name} a permit")
        _id_argument(item)
    bill_permit = parking.add_parser("invoice", help="invoice a permit")
    _id_argument(bill_permit)
    bill_permit.add_argument("--due", required=True)
    occupancy = parking.add_parser("occupancy", help="zone occupancy")
    occupancy.add_argument("--zone-id", type=int, required=True)
    occupancy.add_argument("--date", required=True)
    parking.add_parser("report", help="parking report")

    claim = _actions(_sub(commands, "claim", "insurance claims"))
    file_claim = claim.add_parser("file", help="file a claim")
    file_claim.add_argument("--vessel-id", type=int, required=True)
    file_claim.add_argument("--policy", required=True)
    file_claim.add_argument("--incident-on", required=True)
    file_claim.add_argument("--description", required=True)
    file_claim.add_argument("--claimed-cents", type=int, required=True)
    file_claim.add_argument("--deductible-cents", type=int, default=0)
    file_claim.add_argument("--filed-on", default="")
    claim.add_parser("list", help="list claims")
    show_claim = claim.add_parser("show", help="show one claim")
    _id_argument(show_claim)
    review = claim.add_parser("review", help="start review")
    _id_argument(review)
    approve = claim.add_parser("approve", help="approve a claim")
    _id_argument(approve)
    approve.add_argument("--approved-cents", type=int, required=True)
    deny = claim.add_parser("deny", help="deny a claim")
    _id_argument(deny)
    deny.add_argument("--reason", required=True)
    pay_claim = claim.add_parser("pay", help="pay a claim")
    _id_argument(pay_claim)
    pay_claim.add_argument("--amount-cents", type=int, required=True)
    pay_claim.add_argument("--paid-on", default="")
    payments = claim.add_parser("payments", help="list claim payments")
    _id_argument(payments)
    close_claim = claim.add_parser("close", help="close a claim")
    _id_argument(close_claim)
    claim.add_parser("report", help="claim report")

    comm = _actions(_sub(commands, "comm", "communications log"))
    log_comm = comm.add_parser("log", help="log a communication")
    log_comm.add_argument("--customer-id", type=int, required=True)
    log_comm.add_argument(
        "--channel",
        required=True,
        choices=["email", "sms", "phone", "in_person", "letter"],
    )
    log_comm.add_argument("--direction", required=True, choices=["inbound", "outbound"])
    log_comm.add_argument("--subject", required=True)
    log_comm.add_argument("--follow-up", default="")
    comm.add_parser("list", help="list communications")
    show_comm = comm.add_parser("show", help="show one communication")
    _id_argument(show_comm)
    done = comm.add_parser("done", help="mark done")
    _id_argument(done)
    comm.add_parser("due", help="due follow-ups")
    preference = comm.add_parser("preference", help="show preference")
    preference.add_argument("--customer-id", type=int, required=True)
    set_preference = comm.add_parser("set-preference", help="set preference")
    set_preference.add_argument("--customer-id", type=int, required=True)
    set_preference.add_argument(
        "--channel",
        required=True,
        choices=["email", "sms", "phone", "in_person", "letter"],
    )
    set_preference.add_argument("--marketing-opt-in", action="store_true")
    comm.add_parser("report", help="communications report")

    quote = _actions(_sub(commands, "quote", "berth quotes"))
    create_quote = quote.add_parser("create", help="create a quote")
    create_quote.add_argument("--berth-id", type=int, required=True)
    create_quote.add_argument("--customer-id", type=int, default=0)
    create_quote.add_argument("--vessel-length-cm", type=int, required=True)
    create_quote.add_argument("--starts", required=True)
    create_quote.add_argument("--ends", required=True)
    quote.add_parser("list", help="list quotes")
    show_quote = quote.add_parser("show", help="show one quote")
    _id_argument(show_quote)
    accept = quote.add_parser("accept", help="accept a quote")
    _id_argument(accept)
    quote.add_parser("expire", help="expire open quotes")
    convert = quote.add_parser("convert", help="convert to reservation")
    _id_argument(convert)
    convert.add_argument("--vessel-id", type=int, required=True)
    quote.add_parser("report", help="quote report")

    inspection = _actions(_sub(commands, "inspection", "safety inspections"))
    schedule = inspection.add_parser("schedule", help="schedule an inspection")
    schedule.add_argument(
        "--area",
        required=True,
        choices=["dock", "fuel", "yard", "electrical", "fire", "water"],
    )
    schedule.add_argument("--inspector", required=True)
    schedule.add_argument("--date", required=True)
    schedule.add_argument("--interval-days", type=int, required=True)
    inspection.add_parser("list", help="list inspections")
    show_inspection = inspection.add_parser("show", help="show one inspection")
    _id_argument(show_inspection)
    item = inspection.add_parser("item", help="record an item")
    _id_argument(item)
    item.add_argument("--name", required=True)
    item.add_argument("--result", required=True, choices=["pass", "fail", "na"])
    item.add_argument("--corrective-action", default="")
    item.add_argument("--due", default="")
    complete = inspection.add_parser("complete", help="complete an inspection")
    _id_argument(complete)
    resolve_item = inspection.add_parser("resolve-item", help="resolve an item")
    _id_argument(resolve_item)
    inspection.add_parser("overdue", help="overdue corrective actions")
    inspection.add_parser("due", help="due inspections")
    inspection.add_parser("report", help="inspection report")

    giftcard = _actions(_sub(commands, "giftcard", "gift cards"))
    issue_card = giftcard.add_parser("issue", help="issue a gift card")
    issue_card.add_argument("--amount-cents", type=int, required=True)
    issue_card.add_argument("--expires", required=True)
    issue_card.add_argument("--code", default="")
    issue_card.add_argument("--customer-id", type=int, default=0)
    giftcard.add_parser("list", help="list gift cards")
    show_card = giftcard.add_parser("show", help="show one gift card")
    _id_argument(show_card)
    redeem_card = giftcard.add_parser("redeem", help="redeem a gift card")
    _id_argument(redeem_card)
    redeem_card.add_argument("--invoice-id", type=int, required=True)
    redeem_card.add_argument("--amount-cents", type=int, default=0)
    cancel_card = giftcard.add_parser("cancel", help="cancel a gift card")
    _id_argument(cancel_card)
    giftcard.add_parser("expire", help="expire gift cards")
    redemptions = giftcard.add_parser("redemptions", help="list redemptions")
    _id_argument(redemptions)
    giftcard.add_parser("report", help="gift card report")

    loyalty = _actions(_sub(commands, "loyalty", "loyalty points"))
    earn = loyalty.add_parser("earn", help="earn points from an invoice")
    earn.add_argument("--customer-id", type=int, required=True)
    earn.add_argument("--invoice-id", type=int, required=True)
    redeem_points = loyalty.add_parser("redeem", help="redeem points")
    redeem_points.add_argument("--customer-id", type=int, required=True)
    redeem_points.add_argument("--points", type=int, required=True)
    adjust = loyalty.add_parser("adjust", help="adjust points")
    adjust.add_argument("--customer-id", type=int, required=True)
    adjust.add_argument("--points", type=int, required=True)
    adjust.add_argument("--reference", required=True)
    account = loyalty.add_parser("account", help="show an account")
    account.add_argument("--customer-id", type=int, required=True)
    loyalty.add_parser("accounts", help="list accounts")
    loyalty.add_parser("events", help="list events")
    loyalty.add_parser("report", help="loyalty report")

    weather = _actions(_sub(commands, "weather", "harbour weather"))
    record = weather.add_parser("record", help="record a reading")
    record.add_argument("--observed", required=True)
    record.add_argument("--wind-knots", type=int, required=True)
    record.add_argument("--gust-knots", type=int, required=True)
    record.add_argument("--direction-deg", type=int, required=True)
    record.add_argument("--pressure-x10", type=int, required=True)
    record.add_argument("--temperature-x10", type=int, required=True)
    record.add_argument("--visibility-m", type=int, required=True)
    weather.add_parser("list", help="list readings")
    daily = weather.add_parser("daily", help="daily summary")
    daily.add_argument("--date", required=True)
    gale = weather.add_parser("gale-days", help="gale days in a month")
    gale.add_argument("--month", required=True)
    weather.add_parser("report", help="weather report")

    rental = _actions(_sub(commands, "rental", "equipment rentals"))
    add_equipment = rental.add_parser("equipment-add", help="add equipment")
    add_equipment.add_argument("--code", required=True)
    add_equipment.add_argument("--name", required=True)
    add_equipment.add_argument("--kind", required=True)
    add_equipment.add_argument("--daily-cents", type=int, required=True)
    add_equipment.add_argument("--deposit-cents", type=int, default=0)
    rental.add_parser("equipment", help="list equipment")
    equipment_status = rental.add_parser("equipment-status", help="set equipment status")
    _id_argument(equipment_status)
    equipment_status.add_argument("status", choices=["available", "maintenance", "retired"])
    book_rental = rental.add_parser("book", help="book equipment")
    book_rental.add_argument("--equipment-id", type=int, required=True)
    book_rental.add_argument("--customer-id", type=int, required=True)
    book_rental.add_argument("--starts", required=True)
    book_rental.add_argument("--ends", required=True)
    rental.add_parser("list", help="list rentals")
    show_rental = rental.add_parser("show", help="show one rental")
    _id_argument(show_rental)
    for name in ("checkout", "return", "cancel"):
        item = rental.add_parser(name, help=f"{name} a rental")
        _id_argument(item)
    bill_rental = rental.add_parser("invoice", help="invoice a rental")
    _id_argument(bill_rental)
    bill_rental.add_argument("--due", required=True)
    rental.add_parser("overdue", help="overdue rentals")
    rental.add_parser("report", help="rental report")

    cleaning = _actions(_sub(commands, "cleaning", "boat cleaning"))
    add_plan = cleaning.add_parser("plan-add", help="add a cleaning plan")
    add_plan.add_argument("--vessel-id", type=int, required=True)
    add_plan.add_argument("--frequency-days", type=int, required=True)
    add_plan.add_argument("--price-cents", type=int, required=True)
    add_plan.add_argument("--starts", required=True)
    cleaning.add_parser("plans", help="list plans")
    generate_jobs = cleaning.add_parser("generate", help="generate jobs")
    generate_jobs.add_argument("--horizon", required=True)
    cleaning.add_parser("jobs", help="list jobs")
    show_job = cleaning.add_parser("show", help="show one job")
    _id_argument(show_job)
    for name in ("complete", "skip", "cancel"):
        item = cleaning.add_parser(name, help=f"{name} a job")
        _id_argument(item)
    bill_job = cleaning.add_parser("invoice", help="invoice a job")
    _id_argument(bill_job)
    bill_job.add_argument("--due", required=True)
    cleaning.add_parser("overdue", help="overdue jobs")
    cleaning.add_parser("report", help="cleaning report")

    patrol = _actions(_sub(commands, "patrol", "dock patrols"))
    add_route = patrol.add_parser("route-add", help="add a route")
    add_route.add_argument("--code", required=True)
    add_route.add_argument("--name", required=True)
    add_route.add_argument("--checkpoints", type=int, required=True)
    patrol.add_parser("routes", help="list routes")
    start_patrol = patrol.add_parser("start", help="start a patrol")
    start_patrol.add_argument("--route-id", type=int, required=True)
    start_patrol.add_argument("--staff-id", type=int, required=True)
    start_patrol.add_argument("--started", default="")
    patrol.add_parser("list", help="list patrols")
    show_patrol = patrol.add_parser("show", help="show one patrol")
    _id_argument(show_patrol)
    check = patrol.add_parser("checkpoint", help="check a checkpoint")
    _id_argument(check)
    check.add_argument("--checkpoint", required=True)
    check.add_argument("--checked", default="")
    checks = patrol.add_parser("checks", help="list checks")
    _id_argument(checks)
    for name in ("complete", "abandon"):
        item = patrol.add_parser(name, help=f"{name} a patrol")
        _id_argument(item)
        item.add_argument("--ended", default="")
    patrol.add_parser("report", help="patrol report")

    shop = _actions(_sub(commands, "shop", "chandlery shop"))
    add_product = shop.add_parser("product-add", help="add a product")
    add_product.add_argument("--sku", required=True)
    add_product.add_argument("--name", required=True)
    add_product.add_argument("--price-cents", type=int, required=True)
    add_product.add_argument("--stock", type=int, default=0)
    add_product.add_argument("--reorder-level", type=int, default=0)
    shop.add_parser("products", help="list products")
    restock = shop.add_parser("restock", help="restock a product")
    _id_argument(restock)
    restock.add_argument("--quantity", type=int, required=True)
    shop.add_parser("low-stock", help="low stock products")
    sell = shop.add_parser("sell", help="sell products")
    sell.add_argument("--customer-id", type=int, default=0)
    sell.add_argument("--line", action="append", required=True, help="product_id:quantity")
    shop.add_parser("sales", help="list sales")
    show_sale = shop.add_parser("show", help="show one sale")
    _id_argument(show_sale)
    refund = shop.add_parser("refund", help="refund a sale")
    _id_argument(refund)
    shop.add_parser("report", help="sales report")

    laundry = _actions(_sub(commands, "laundry", "laundry"))
    add_machine = laundry.add_parser("machine-add", help="add a machine")
    add_machine.add_argument("--code", required=True)
    add_machine.add_argument("--kind", required=True, choices=["washer", "dryer"])
    add_machine.add_argument("--price-cents", type=int, required=True)
    add_machine.add_argument("--cycle-minutes", type=int, required=True)
    laundry.add_parser("machines", help="list machines")
    machine_status = laundry.add_parser("machine-status", help="set machine status")
    _id_argument(machine_status)
    machine_status.add_argument("status", choices=["available", "maintenance", "retired"])
    start_cycle = laundry.add_parser("start", help="start a cycle")
    start_cycle.add_argument("--machine-id", type=int, required=True)
    start_cycle.add_argument("--customer-id", type=int, required=True)
    start_cycle.add_argument("--started", default="")
    laundry.add_parser("cycles", help="list cycles")
    show_cycle = laundry.add_parser("show", help="show one cycle")
    _id_argument(show_cycle)
    for name in ("complete", "cancel"):
        item = laundry.add_parser(name, help=f"{name} a cycle")
        _id_argument(item)
    laundry.add_parser("complete-due", help="complete due cycles")
    bill_cycles = laundry.add_parser("invoice", help="invoice cycles")
    bill_cycles.add_argument("--customer-id", type=int, required=True)
    bill_cycles.add_argument("--due", required=True)
    laundry.add_parser("report", help="laundry report")

    fuel_price = _actions(_sub(commands, "fuel-price", "fuel prices"))
    set_price = fuel_price.add_parser("set", help="set a fuel price")
    set_price.add_argument("--type", required=True, choices=["diesel", "petrol"])
    set_price.add_argument("--price-cents", type=int, required=True)
    set_price.add_argument("--effective", required=True)
    fuel_price.add_parser("list", help="list fuel prices")
    price_on = fuel_price.add_parser("on", help="price on a date")
    price_on.add_argument("--type", required=True, choices=["diesel", "petrol"])
    price_on.add_argument("--date", required=True)
    fuel_price.add_parser("report", help="price change report")

    tide = _actions(_sub(commands, "tide", "tide tables"))
    record_tide = tide.add_parser("record", help="record a tide event")
    record_tide.add_argument("--at", required=True)
    record_tide.add_argument("--kind", required=True, choices=["high", "low"])
    record_tide.add_argument("--height-cm", type=int, required=True)
    tide.add_parser("list", help="list tide events")
    next_tide = tide.add_parser("next", help="next tide")
    next_tide.add_argument("--after", required=True)
    tide_range = tide.add_parser("range", help="tidal range")
    tide_range.add_argument("--date", required=True)
    tide.add_parser("report", help="tide report")

    budget = _actions(_sub(commands, "budget", "operating budgets"))
    set_budget = budget.add_parser("set", help="set a budget")
    set_budget.add_argument("--category", required=True)
    set_budget.add_argument("--month", required=True)
    set_budget.add_argument("--budgeted-cents", type=int, required=True)
    budget.add_parser("list", help="list budgets")
    expense = budget.add_parser("expense", help="record an expense")
    expense.add_argument("--category", required=True)
    expense.add_argument("--date", required=True)
    expense.add_argument("--amount-cents", type=int, required=True)
    expense.add_argument("--description", default="")
    budget.add_parser("expenses", help="list expenses")
    actual = budget.add_parser("actual", help="budget vs actual")
    actual.add_argument("--month", required=True)
    overspent = budget.add_parser("overspent", help="overspent categories")
    overspent.add_argument("--month", required=True)
    yearly = budget.add_parser("yearly", help="yearly summary")
    yearly.add_argument("--year", type=int, required=True)

    asset = _actions(_sub(commands, "asset", "fixed assets"))
    register_asset = asset.add_parser("register", help="register an asset")
    register_asset.add_argument("--code", required=True)
    register_asset.add_argument("--name", required=True)
    register_asset.add_argument("--category", required=True)
    register_asset.add_argument("--purchased", required=True)
    register_asset.add_argument("--cost-cents", type=int, required=True)
    register_asset.add_argument("--life-months", type=int, required=True)
    register_asset.add_argument("--salvage-cents", type=int, default=0)
    asset.add_parser("list", help="list assets")
    show_asset = asset.add_parser("show", help="show one asset")
    _id_argument(show_asset)
    book_value = asset.add_parser("book-value", help="book value")
    _id_argument(book_value)
    book_value.add_argument("--date", required=True)
    schedule_asset = asset.add_parser("schedule", help="depreciation schedule")
    _id_argument(schedule_asset)
    dispose = asset.add_parser("dispose", help="dispose an asset")
    _id_argument(dispose)
    dispose.add_argument("--date", required=True)
    asset.add_parser("report", help="asset report")

    dredging = _actions(_sub(commands, "dredging", "dredging projects"))
    project_add = dredging.add_parser("project-add", help="add a project")
    project_add.add_argument("--name", required=True)
    project_add.add_argument("--area", required=True)
    project_add.add_argument("--planned-m3", type=int, required=True)
    project_add.add_argument("--budget-cents", type=int, required=True)
    project_add.add_argument("--starts", required=True)
    dredging.add_parser("list", help="list projects")
    show_project = dredging.add_parser("show", help="show one project")
    _id_argument(show_project)
    start_project = dredging.add_parser("start", help="start a project")
    _id_argument(start_project)
    log_dredging = dredging.add_parser("log", help="log dredging")
    log_dredging.add_argument("--project", type=int, required=True)
    log_dredging.add_argument("--date", required=True)
    log_dredging.add_argument("--volume-m3", type=int, required=True)
    log_dredging.add_argument("--cost-cents", type=int, default=0)
    dredging.add_parser("logs", help="list logs")
    complete_project = dredging.add_parser("complete", help="complete")
    _id_argument(complete_project)
    complete_project.add_argument("--force", action="store_true")
    cancel_project = dredging.add_parser("cancel", help="cancel")
    _id_argument(cancel_project)
    dredging.add_parser("report", help="dredging report")

    water = _actions(_sub(commands, "water", "water quality"))
    record_sample = water.add_parser("record", help="record a sample")
    record_sample.add_argument("--at", required=True)
    record_sample.add_argument("--location", required=True)
    record_sample.add_argument("--ph-x100", type=int, required=True)
    record_sample.add_argument("--do-x10", type=int, required=True)
    record_sample.add_argument("--turbidity-x10", type=int, required=True)
    record_sample.add_argument("--ecoli", type=int, required=True)
    record_sample.add_argument("--temp-x10", type=int, required=True)
    water.add_parser("list", help="list samples")
    show_sample = water.add_parser("show", help="show one sample")
    _id_argument(show_sample)
    monthly_water = water.add_parser("monthly", help="monthly report")
    monthly_water.add_argument("--month", required=True)
    water.add_parser("alerts", help="noncompliant alerts")

    cart = _actions(_sub(commands, "cart", "dock carts"))
    add_cart = cart.add_parser("add", help="add a cart")
    add_cart.add_argument("--code", required=True)
    cart.add_parser("list", help="list carts")
    show_cart = cart.add_parser("show", help="show one cart")
    _id_argument(show_cart)
    checkout_cart = cart.add_parser("checkout", help="check out a cart")
    checkout_cart.add_argument("--cart", type=int, required=True)
    checkout_cart.add_argument("--customer", type=int, required=True)
    checkout_cart.add_argument("--at", default="")
    cart.add_parser("checkouts", help="list checkouts")
    return_cart = cart.add_parser("return", help="return a cart")
    _id_argument(return_cart)
    return_cart.add_argument("--at", default="")
    lost_cart = cart.add_parser("lost", help="mark lost")
    _id_argument(lost_cart)
    cart.add_parser("overdue", help="overdue checkouts")
    cart.add_parser("report", help="cart report")

    ferry = _actions(_sub(commands, "ferry", "harbour ferry"))
    route_add = ferry.add_parser("route-add", help="add a route")
    route_add.add_argument("--code", required=True)
    route_add.add_argument("--origin", required=True)
    route_add.add_argument("--destination", required=True)
    route_add.add_argument("--capacity", type=int, required=True)
    route_add.add_argument("--fare-cents", type=int, required=True)
    ferry.add_parser("routes", help="list routes")
    schedule_trip = ferry.add_parser("schedule-trip", help="schedule")
    schedule_trip.add_argument("--route", type=int, required=True)
    schedule_trip.add_argument("--departs", required=True)
    ferry.add_parser("trips", help="list trips")
    show_trip = ferry.add_parser("show", help="show one trip")
    _id_argument(show_trip)
    book_ticket = ferry.add_parser("book", help="book tickets")
    book_ticket.add_argument("--trip", type=int, required=True)
    book_ticket.add_argument("--passenger", required=True)
    book_ticket.add_argument("--seats", type=int, default=1)
    ferry.add_parser("tickets", help="list tickets")
    board_ticket = ferry.add_parser("board", help="board a ticket")
    _id_argument(board_ticket)
    depart_trip = ferry.add_parser("depart", help="depart a trip")
    _id_argument(depart_trip)
    ferry.add_parser("report", help="ferry report")

    diving = _actions(_sub(commands, "diving", "diving services"))
    schedule_dive = diving.add_parser("schedule-job", help="schedule")
    schedule_dive.add_argument("--vessel", type=int, required=True)
    schedule_dive.add_argument("--customer", type=int, required=True)
    schedule_dive.add_argument(
        "--kind",
        required=True,
        choices=["hull_clean", "propeller", "anode", "inspection"],
    )
    schedule_dive.add_argument("--date", required=True)
    schedule_dive.add_argument("--price-cents", type=int, required=True)
    diving.add_parser("list", help="list dive jobs")
    show_dive = diving.add_parser("show", help="show one job")
    _id_argument(show_dive)
    complete_dive = diving.add_parser("complete", help="complete")
    _id_argument(complete_dive)
    invoice_dive = diving.add_parser("invoice", help="invoice")
    _id_argument(invoice_dive)
    invoice_dive.add_argument("--due", required=True)
    diving.add_parser("overdue", help="overdue jobs")
    diving.add_parser("report", help="diving report")

    sail = _actions(_sub(commands, "sail-repair", "sail loft"))
    receive_sail = sail.add_parser("receive", help="receive a sail")
    receive_sail.add_argument("--customer", type=int, required=True)
    receive_sail.add_argument("--vessel", type=int, default=0)
    receive_sail.add_argument("--type", required=True)
    receive_sail.add_argument("--date", required=True)
    receive_sail.add_argument("--quote-cents", type=int, required=True)
    sail.add_parser("list", help="list sail jobs")
    show_sail = sail.add_parser("show", help="show one job")
    _id_argument(show_sail)
    start_sail = sail.add_parser("start", help="start work")
    _id_argument(start_sail)
    ready_sail = sail.add_parser("ready", help="mark ready")
    _id_argument(ready_sail)
    ready_sail.add_argument("--final-cents", type=int, required=True)
    collect_sail = sail.add_parser("collect", help="collect")
    _id_argument(collect_sail)
    invoice_sail = sail.add_parser("invoice", help="invoice")
    _id_argument(invoice_sail)
    invoice_sail.add_argument("--due", required=True)
    sail.add_parser("report", help="sail repair report")

    transport = _actions(_sub(commands, "transport", "boat transport"))
    book_transport = transport.add_parser("book", help="book transport")
    book_transport.add_argument("--vessel", type=int, required=True)
    book_transport.add_argument("--customer", type=int, required=True)
    book_transport.add_argument("--origin", required=True)
    book_transport.add_argument("--destination", required=True)
    book_transport.add_argument("--distance-km", type=int, required=True)
    book_transport.add_argument("--date", required=True)
    book_transport.add_argument("--rate-cents", type=int, required=True)
    transport.add_parser("list", help="list transport jobs")
    show_transport = transport.add_parser("show", help="show one job")
    _id_argument(show_transport)
    start_transport = transport.add_parser("start", help="start")
    _id_argument(start_transport)
    deliver_transport = transport.add_parser("deliver", help="deliver")
    _id_argument(deliver_transport)
    invoice_transport = transport.add_parser("invoice", help="invoice")
    _id_argument(invoice_transport)
    invoice_transport.add_argument("--due", required=True)
    transport.add_parser("report", help="transport report")

    wifi = _actions(_sub(commands, "wifi", "wifi vouchers"))
    plan_add = wifi.add_parser("plan-add", help="add a plan")
    plan_add.add_argument("--code", required=True)
    plan_add.add_argument("--days", type=int, required=True)
    plan_add.add_argument("--price-cents", type=int, required=True)
    plan_add.add_argument("--data-mb", type=int, required=True)
    wifi.add_parser("plans", help="list plans")
    issue_voucher = wifi.add_parser("issue", help="issue a voucher")
    issue_voucher.add_argument("--plan", type=int, required=True)
    issue_voucher.add_argument("--date", default="")
    issue_voucher.add_argument("--customer", type=int, default=0)
    issue_voucher.add_argument("--code", default="")
    wifi.add_parser("list", help="list vouchers")
    show_voucher = wifi.add_parser("show", help="show one voucher")
    _id_argument(show_voucher)
    check_voucher = wifi.add_parser("check-voucher", help="check")
    check_voucher.add_argument("--code", required=True)
    check_voucher.add_argument("--date", default="")
    usage = wifi.add_parser("usage", help="record usage")
    _id_argument(usage)
    usage.add_argument("--data-mb", type=int, required=True)
    usage.add_argument("--date", default="")
    revoke = wifi.add_parser("revoke", help="revoke a voucher")
    _id_argument(revoke)
    wifi.add_parser("report", help="wifi report")

    engine = _actions(_sub(commands, "engine", "engine service"))
    schedule_engine = engine.add_parser("schedule-job", help="schedule")
    schedule_engine.add_argument("--vessel", type=int, required=True)
    schedule_engine.add_argument("--customer", type=int, required=True)
    schedule_engine.add_argument("--kind", required=True)
    schedule_engine.add_argument("--date", required=True)
    schedule_engine.add_argument("--hours", type=int, required=True)
    schedule_engine.add_argument("--labour-cents", type=int, required=True)
    schedule_engine.add_argument("--parts-cents", type=int, required=True)
    engine.add_parser("list", help="list jobs")
    show_engine = engine.add_parser("show", help="show one job")
    _id_argument(show_engine)
    complete_engine = engine.add_parser("complete", help="complete")
    _id_argument(complete_engine)
    invoice_engine = engine.add_parser("invoice", help="invoice")
    _id_argument(invoice_engine)
    invoice_engine.add_argument("--due", required=True)
    engine.add_parser("overdue", help="overdue jobs")
    engine.add_parser("report", help="report")

    engine.add_parser("due", help="service due report")

    rigging = _actions(_sub(commands, "rigging", "rigging"))
    schedule_rigging = rigging.add_parser("schedule-job", help="schedule")
    schedule_rigging.add_argument("--vessel", type=int, required=True)
    schedule_rigging.add_argument("--customer", type=int, required=True)
    schedule_rigging.add_argument("--kind", required=True)
    schedule_rigging.add_argument("--date", required=True)
    schedule_rigging.add_argument("--price-cents", type=int, required=True)
    rigging.add_parser("list", help="list jobs")
    show_rigging = rigging.add_parser("show", help="show one job")
    _id_argument(show_rigging)
    complete_rigging = rigging.add_parser("complete", help="complete")
    _id_argument(complete_rigging)
    invoice_rigging = rigging.add_parser("invoice", help="invoice")
    _id_argument(invoice_rigging)
    invoice_rigging.add_argument("--due", required=True)
    rigging.add_parser("overdue", help="overdue jobs")
    rigging.add_parser("report", help="report")

    add_rigging_item = rigging.add_parser("add-item", help="add item")
    add_rigging_item.add_argument("--job", type=int, required=True)
    add_rigging_item.add_argument("--description", required=True)
    add_rigging_item.add_argument("--quantity", type=int, required=True)
    add_rigging_item.add_argument("--unit-cents", type=int, required=True)
    rigging_items = rigging.add_parser("items", help="list items")
    _id_argument(rigging_items)

    electronics = _actions(_sub(commands, "electronics", "marine electronics"))
    schedule_electronics = electronics.add_parser("schedule-job", help="schedule")
    schedule_electronics.add_argument("--vessel", type=int, required=True)
    schedule_electronics.add_argument("--customer", type=int, required=True)
    schedule_electronics.add_argument("--device", required=True)
    schedule_electronics.add_argument("--kind", required=True)
    schedule_electronics.add_argument("--date", required=True)
    schedule_electronics.add_argument("--price-cents", type=int, required=True)
    electronics.add_parser("list", help="list jobs")
    show_electronics = electronics.add_parser("show", help="show one job")
    _id_argument(show_electronics)
    complete_electronics = electronics.add_parser("complete", help="complete")
    _id_argument(complete_electronics)
    invoice_electronics = electronics.add_parser("invoice", help="invoice")
    _id_argument(invoice_electronics)
    invoice_electronics.add_argument("--due", required=True)
    electronics.add_parser("overdue", help="overdue jobs")
    electronics.add_parser("report", help="report")

    warranty = electronics.add_parser("warranty", help="warranty check")
    _id_argument(warranty)

    valeting = _actions(_sub(commands, "valeting", "boat valeting"))
    package_add = valeting.add_parser("package-add", help="add package")
    package_add.add_argument("--code", required=True)
    package_add.add_argument("--name", required=True)
    package_add.add_argument("--price-cents", type=int, required=True)
    package_add.add_argument("--hours-x10", type=int, required=True)
    valeting.add_parser("packages", help="list packages")
    book_valeting = valeting.add_parser("book", help="book valeting")
    book_valeting.add_argument("--package", type=int, required=True)
    book_valeting.add_argument("--vessel", type=int, required=True)
    book_valeting.add_argument("--customer", type=int, required=True)
    book_valeting.add_argument("--date", required=True)
    valeting.add_parser("list", help="list jobs")
    show_valeting = valeting.add_parser("show", help="show one job")
    _id_argument(show_valeting)
    complete_valeting = valeting.add_parser("complete", help="complete")
    _id_argument(complete_valeting)
    invoice_valeting = valeting.add_parser("invoice", help="invoice")
    _id_argument(invoice_valeting)
    invoice_valeting.add_argument("--due", required=True)
    valeting.add_parser("overdue", help="overdue jobs")
    valeting.add_parser("report", help="report")

    report = _actions(_sub(commands, "report", "reports"))
    occupancy = report.add_parser("occupancy", help="berth occupancy for a window")
    occupancy.add_argument("--start", required=True)
    occupancy.add_argument("--end", required=True)
    report.add_parser("arrears", help="unpaid balances by age")
    report.add_parser("revenue", help="paid revenue by month")
    customers = report.add_parser("customers", help="top customers and collection rate")
    customers.add_argument("--limit", type=int, default=5)
    statement = report.add_parser("statement", help="one customer's statement")
    statement.add_argument("--customer-id", type=int, required=True)
    insurance = report.add_parser("insurance", help="insurance expiry alerts")
    insurance.add_argument("--within-days", type=int, default=30)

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
    read_only = (
        args.command in {"doctor", "export", "report", "audit"}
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
            "stays",
            "weekly",
            "payroll",
            "statement",
            "insurance",
            "export-customers",
            "export-berths",
            "check",
            "quote",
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
                "regatta",
                "deposit",
                "dunning",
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
            }:
                access = "admin"
            actors.authorize(conn, args.actor, access)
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
    # A partial answer (some CSV rows rejected) is exit 1, not success.
    if isinstance(payload, dict) and payload.get("errors"):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
