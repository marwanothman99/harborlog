"""Core marina operations: customers, vessels, berths, bookings, billing, crew."""

from __future__ import annotations

import argparse

from moorwise.cli_common import (
    actions,
    choice,
    flag,
    id_argument,
    id_leaf,
    list_action,
    optional,
    optional_int,
    positional,
    required,
    required_choice,
    required_int,
    subcommand,
)


def add_core_commands(
    commands: argparse._SubParsersAction,  # type: ignore[type-arg]
) -> None:
    subcommand(commands, "init", "create or migrate the database")
    doctor = subcommand(commands, "doctor", "run deep database and operational checks")
    optional(doctor, "--backup-dir")
    optional_int(doctor, "--max-backup-age-days", default=7)
    subcommand(commands, "health", "read-only health probe")
    subcommand(commands, "metrics", "read-only operational metrics snapshot")
    completions = subcommand(commands, "completions", "print a shell completion script")
    choice(completions, "shell", ["bash", "zsh", "fish"])
    subcommand(commands, "man", "print the moorwise(1) manual page (roff)")

    customer = actions(subcommand(commands, "customer", "customers"))
    add = customer.add_parser("add", help="add a customer")
    required(add, "--name", "--email")
    optional(add, "--phone")
    choice(add, "--kind", ["individual", "company"], default="individual")
    optional(add, "--notes")
    listing = customer.add_parser("list", help="list customers")
    optional(listing, "--search", "--status")
    optional_int(listing, "--limit", default=500)
    id_leaf(customer, "show", "show one customer")
    status = id_leaf(customer, "status", "set customer status")
    choice(status, "status", ["active", "suspended", "closed"])

    vessel = actions(subcommand(commands, "vessel", "vessels"))
    add = vessel.add_parser("add", help="add a vessel")
    required_int(add, "--customer-id")
    required(add, "--name", "--registration")
    add.add_argument("--type", default="sail")
    required_int(add, "--length-cm", "--beam-cm", "--draft-cm")
    optional(add, "--insurance-expiry")
    listing = vessel.add_parser("list", help="list vessels")
    optional_int(listing, "--customer-id")
    optional_int(listing, "--limit", default=500)
    id_leaf(vessel, "show", "show one vessel")

    berth = actions(subcommand(commands, "berth", "berths"))
    add = berth.add_parser("add", help="add a berth")
    required(add, "--code", "--pontoon")
    required_int(add, "--length-cm", "--beam-cm", "--draft-cm", "--nightly-cents")
    flag(add, "--power", "--water")
    listing = berth.add_parser("list", help="list berths")
    optional(listing, "--pontoon", "--status")
    optional_int(listing, "--limit", default=500)
    id_leaf(berth, "show", "show one berth")
    status = id_leaf(berth, "status", "set berth status")
    choice(status, "status", ["available", "maintenance", "closed"])
    availability = id_leaf(berth, "availability", "first free window on a berth")
    required(availability, "--earliest")
    required_int(availability, "--nights")

    reservation = actions(subcommand(commands, "reservation", "reservations"))
    book = reservation.add_parser("book", help="book a berth for a vessel")
    required_int(book, "--vessel-id", "--berth-id")
    book.add_argument("--start", required=True, help="arrival date YYYY-MM-DD")
    book.add_argument("--end", required=True, help="checkout date YYYY-MM-DD")
    listing = reservation.add_parser("list", help="list reservations")
    optional_int(listing, "--berth-id")
    optional(listing, "--status", "--from-date", "--to-date")
    optional_int(listing, "--limit", default=500)
    id_leaf(reservation, "show", "show one reservation")
    for name in ("check-in", "check-out", "cancel", "no-show"):
        item = reservation.add_parser(name, help=f"mark reservation {name}")
        id_argument(item)

    contract = actions(subcommand(commands, "contract", "long-term contracts"))
    create = contract.add_parser("create", help="create a contract")
    required_int(create, "--vessel-id", "--berth-id")
    required(create, "--start", "--end")
    required_int(create, "--monthly-cents")
    optional_int(create, "--deposit-cents")
    flag(create, "--activate")
    listing = contract.add_parser("list", help="list contracts")
    optional(listing, "--status")
    optional_int(listing, "--limit", default=500)
    id_leaf(contract, "show", "show one contract")
    for name in ("activate", "end", "terminate"):
        item = contract.add_parser(name, help=f"{name} a contract")
        id_argument(item)
    bill = id_leaf(contract, "invoice", "invoice one contract period")
    required(bill, "--period-start", "--period-end", "--due")
    flag(bill, "--include-deposit")

    invoice = actions(subcommand(commands, "invoice", "invoices and payments"))
    create = invoice.add_parser("create", help="create a draft invoice")
    required_int(create, "--customer-id")
    required(create, "--due")
    create.add_argument(
        "--line",
        action="append",
        required=True,
        help="'description:quantity:unit_cents', repeatable",
    )
    optional_int(create, "--tax-basis-points")
    listing = invoice.add_parser("list", help="list invoices")
    optional_int(listing, "--customer-id")
    optional(listing, "--status", "--overdue-as-of")
    optional_int(listing, "--limit", default=500)
    id_leaf(invoice, "show", "show one invoice")
    issue = id_leaf(invoice, "issue", "issue a draft invoice")
    required(issue, "--date")
    void = id_leaf(invoice, "void", "void an invoice")
    required(void, "--reason")
    pay = id_leaf(invoice, "pay", "record a payment")
    optional_int(pay, "--amount-cents")
    pay.add_argument("--amount", default="", help="money amount such as 12.34 or $1,234.56")
    required_choice(pay, "--method", ["card", "transfer", "cash", "other"])
    required(pay, "--date")
    optional(pay, "--reference")

    late = id_leaf(invoice, "late-fee", "invoice the late fee on an overdue invoice")
    optional_int(late, "--monthly-basis-points", default=150)
    optional_int(late, "--grace-days", default=5)
    split = id_leaf(invoice, "split", "split a draft invoice across customers")
    split.add_argument("--customer-id", type=int, action="append", required=True)
    split.add_argument("--weight", type=int, action="append", required=True)
    required(split, "--due")

    meter = actions(subcommand(commands, "meter", "utility meters"))
    bill = meter.add_parser("bill", help="invoice unbilled utility consumption")
    required_int(bill, "--berth-id", "--customer-id")
    required(bill, "--due")
    record = meter.add_parser("record", help="record a meter reading")
    required_int(record, "--berth-id")
    required_choice(record, "--utility", ["electricity", "water"])
    required_int(record, "--reading")
    required(record, "--date")

    work = actions(subcommand(commands, "work", "maintenance work orders"))
    create = work.add_parser("create", help="create a work order")
    required(create, "--title")
    optional_int(create, "--berth-id", "--vessel-id")
    optional(create, "--description")
    create.add_argument("--priority", default="normal")
    optional(create, "--assignee", "--due")
    optional_int(create, "--estimated-cents", "--recurrence-days")
    work.add_parser("queue", help="open work in urgency order")
    work.add_parser("sla", help="work orders breaching their SLA")
    work.add_parser("recurring", help="recurring work now due")
    id_leaf(work, "show", "show one work order")
    for name in ("start", "block", "reopen", "done", "cancel"):
        item = work.add_parser(name, help=f"mark work order {name}")
        id_argument(item)
        item.add_argument("--actual-cents", type=int, default=-1)

    waitlist = actions(subcommand(commands, "waitlist", "waitlist"))
    join = waitlist.add_parser("join", help="join the waitlist")
    required_int(join, "--vessel-id")
    required(join, "--start", "--end")
    flag(join, "--power", "--water")
    id_leaf(waitlist, "matches", "berths matching an entry")
    for name in ("offer", "place", "withdraw"):
        item = waitlist.add_parser(name, help=f"mark waitlist entry {name}")
        id_argument(item)

    fuel = actions(subcommand(commands, "fuel", "fuel dock"))
    tank = fuel.add_parser("tank-add", help="add a fuel tank")
    required(tank, "--code")
    required_choice(tank, "--fuel-type", ["diesel", "petrol"])
    required_int(tank, "--capacity-litres")
    optional_int(tank, "--reorder-litres", "--initial-litres")
    list_action(fuel, "tank-list", "list fuel tanks")
    fuel.add_parser("status", help="tank levels and low-stock flags")
    deliver = fuel.add_parser("deliver", help="record a fuel delivery")
    required_int(deliver, "--tank-id", "--litres", "--unit-cost-cents")
    required(deliver, "--supplier", "--date")
    sell = fuel.add_parser("sell", help="record a fuel sale")
    required_int(sell, "--tank-id")
    optional_int(sell, "--vessel-id")
    required_int(sell, "--litres", "--unit-cents")
    required(sell, "--date")
    invoice_sale = id_leaf(fuel, "invoice-sale", "invoice a fuel sale")
    required(invoice_sale, "--due")
    fuel.add_parser("report", help="fuel sales by type and month")

    yard = actions(subcommand(commands, "yard", "haul-out yard"))
    space = yard.add_parser("space-add", help="add a yard space")
    required(space, "--code")
    required_int(space, "--length-cm", "--beam-cm")
    list_action(yard, "space-list", "list yard spaces")
    space_status = id_leaf(yard, "space-status", "set yard space status")
    choice(space_status, "status", ["available", "maintenance", "closed"])
    schedule = yard.add_parser("schedule", help="schedule a haul-out")
    required_int(schedule, "--vessel-id", "--space-id")
    required(schedule, "--lift")
    optional(schedule, "--launch")
    required_int(schedule, "--daily-cents")
    list_action(yard, "list", "list haul-outs")
    id_leaf(yard, "show", "show one haul-out")
    for name in ("lift", "launch", "cancel"):
        item = yard.add_parser(name, help=f"{name} a haul-out")
        id_argument(item)
        optional(item, "--date")
    invoice_haul = id_leaf(yard, "invoice", "invoice a launched haul-out")
    required(invoice_haul, "--due")
    yard.add_parser("report", help="yard occupancy now")

    crew = actions(subcommand(commands, "crew", "staff and shifts"))
    staff = crew.add_parser("staff-add", help="add a staff member")
    required(staff, "--name", "--email")
    required_choice(
        staff, "--role", ["dockhand", "mechanic", "fuel_attendant", "manager", "cleaner"]
    )
    required_int(staff, "--hourly-cents")
    list_action(crew, "staff-list", "list staff")
    staff_status = id_leaf(crew, "staff-status", "set staff status")
    choice(staff_status, "status", ["active", "inactive"])
    shift = crew.add_parser("shift", help="schedule a shift")
    required_int(shift, "--staff-id")
    shift.add_argument("--starts", required=True, help="YYYY-MM-DDTHH:MM")
    shift.add_argument("--ends", required=True, help="YYYY-MM-DDTHH:MM")
    list_action(crew, "shift-list", "list shifts")
    for name in ("complete", "cancel-shift"):
        item = crew.add_parser(name, help=f"{name} a shift")
        id_argument(item)
    weekly = crew.add_parser("weekly", help="minutes rostered in a week")
    required(weekly, "--week-start")
    payroll = crew.add_parser("payroll", help="pay for completed shifts")
    payroll.add_argument("--start", required=True, help="YYYY-MM-DDTHH:MM")
    payroll.add_argument("--end", required=True, help="YYYY-MM-DDTHH:MM")

    csv_cmd = actions(subcommand(commands, "csv", "CSV import and export"))
    for name in ("export-customers", "export-berths"):
        item = csv_cmd.add_parser(name, help=f"{name.replace('-', ' ')} as CSV")
        optional(item, "--out")
    for name in ("import-customers", "import-berths"):
        item = csv_cmd.add_parser(name, help=f"{name.replace('-', ' ')} from CSV")
        positional(item, "file")
