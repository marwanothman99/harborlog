"""CLI handlers: parse-shaped arguments in, domain call, payload out.

Each handler returns the payload to render. Negative answers raise typed
errors; the CLI maps them to the documented exit statuses.
"""

from __future__ import annotations

import argparse
import sqlite3

from moorwise import bookings, contract_billing, contracts, registry
from moorwise.billing import get_invoice
from moorwise.doctor import doctor
from moorwise.errors import ValidationError
from moorwise.handlers_depth import dispatch_depth
from moorwise.handlers_operations import dispatch_operations
from moorwise.metrics import metrics
from moorwise.operations import get_work_order
from moorwise.store import health, integrity_ok


def dispatch(conn: sqlite3.Connection, actor: str, args: argparse.Namespace) -> object:
    command = args.command
    action = args.action
    key = f"{command} {action}".strip()

    if action == "show" and command not in {
        "yard",
        "event",
        "pass",
        "service",
        "credit",
        "deposit",
        "document",
        "credit-limit",
        "brokerage",
        "sublet",
        "incident",
        "visitor",
        "survey",
        "parking",
        "actor",
        "claim",
        "comm",
        "quote",
        "inspection",
        "giftcard",
        "rental",
        "cleaning",
        "patrol",
        "shop",
        "ice-bait",
        "laundry",
        "asset",
        "dredging",
        "water",
        "buoy",
        "cart",
        "ferry",
        "diving",
        "sail-repair",
        "transport",
        "wifi",
        "engine",
        "rigging",
        "electronics",
        "valeting",
        "pilotage",
        "towage",
        "harbour-dues",
        "salvage",
        "antifouling",
        "carpentry",
        "plumbing",
        "upholstery",
        "shuttle",
        "bike",
        "kayak",
        "fishing",
        "paddleboard",
        "dinghy",
        "tour",
        "boat-show",
        "jetski",
        "parasail",
        "crane",
        "helipad",
        "picnic",
        "ramp",
        "gym",
        "clubhouse",
        "courtesy",
        "observatory",
        "sauna",
        "pool",
        "court",
        "bowling",
        "arcade",
        "library",
        "yoga",
        "coworking",
        "karaoke",
        "hot-tub",
        "recording",
        "water-taxi",
        "trailer",
        "bait-freezer",
        "outboard",
        "pressure-wash",
        "solar-clean",
        "cinema",
        "kennel",
        "battery-locker",
        "pilates",
        "escape-room",
        "climbing",
        "squash",
        "dance",
        "photo-studio",
        "massage",
        "spinning",
        "martial-arts",
        "boxing",
        "rowing",
        "fencing",
        "archery",
        "badminton",
        "basketball",
        "golf-sim",
        "table-tennis",
        "volleyball",
    }:
        getters = {
            "customer": registry.get_customer,
            "vessel": registry.get_vessel,
            "berth": registry.get_berth,
            "reservation": bookings.get_reservation,
            "contract": contracts.get_contract,
            "invoice": get_invoice,
            "work": get_work_order,
        }
        return getters[command](conn, args.id)
    if key == "init":
        return {"database": args.db, "integrity": "ok" if integrity_ok(conn) else "failed"}
    if key == "health":
        return health(conn)
    if key == "metrics":
        return metrics(conn)
    if key == "doctor":
        return doctor(
            conn,
            database_path=args.db,
            backup_dir=args.backup_dir or None,
            max_backup_age_days=args.max_backup_age_days,
        )

    if command == "customer":
        if action == "add":
            return registry.create_customer(
                conn,
                actor,
                name=args.name,
                email=args.email,
                phone=args.phone,
                kind=args.kind,
                notes=args.notes,
            )
        if action == "list":
            return registry.list_customers(
                conn, search=args.search, status=args.status, limit=args.limit
            )
        if action == "status":
            return registry.set_customer_status(conn, actor, args.id, args.status)

    if command == "vessel":
        if action == "add":
            return registry.create_vessel(
                conn,
                actor,
                customer_id=args.customer_id,
                name=args.name,
                registration=args.registration,
                vessel_type=args.type,
                length_cm=args.length_cm,
                beam_cm=args.beam_cm,
                draft_cm=args.draft_cm,
                insurance_expiry=args.insurance_expiry,
            )
        if action == "list":
            return registry.list_vessels(conn, customer_id=args.customer_id, limit=args.limit)

    if command == "berth":
        if action == "add":
            return registry.create_berth(
                conn,
                actor,
                code=args.code,
                pontoon=args.pontoon,
                length_cm=args.length_cm,
                beam_cm=args.beam_cm,
                draft_cm=args.draft_cm,
                nightly_cents=args.nightly_cents,
                has_power=args.power,
                has_water=args.water,
            )
        if action == "list":
            return registry.list_berths(
                conn, pontoon=args.pontoon, status=args.status, limit=args.limit
            )
        if action == "status":
            return registry.set_berth_status(conn, actor, args.id, args.status)
        if action == "availability":
            return bookings.berth_availability(conn, args.id, args.earliest, args.nights)

    if command == "reservation":
        if action == "book":
            return bookings.book_reservation(
                conn,
                actor,
                vessel_id=args.vessel_id,
                berth_id=args.berth_id,
                start=args.start,
                end=args.end,
            )
        if action == "list":
            return bookings.list_reservations(
                conn,
                berth_id=args.berth_id,
                status=args.status,
                from_date=args.from_date,
                to_date=args.to_date,
                limit=args.limit,
            )
        targets = {
            "check-in": "checked_in",
            "check-out": "completed",
            "cancel": "cancelled",
            "no-show": "no_show",
        }
        if action in targets:
            return bookings.transition_reservation(conn, actor, args.id, targets[action])

    if command == "contract":
        if action == "create":
            return contracts.create_contract(
                conn,
                actor,
                vessel_id=args.vessel_id,
                berth_id=args.berth_id,
                start=args.start,
                end=args.end,
                monthly_cents=args.monthly_cents,
                deposit_cents=args.deposit_cents,
                activate=args.activate,
            )
        if action == "list":
            return contracts.list_contracts(conn, status=args.status, limit=args.limit)
        targets = {"activate": "active", "end": "ended", "terminate": "terminated"}
        if action in targets:
            return contracts.transition_contract(conn, actor, args.id, targets[action])
        if action == "invoice":
            return contract_billing.invoice_from_contract(
                conn,
                actor,
                contract_id=args.id,
                period_start=args.period_start,
                period_end=args.period_end,
                due_date=args.due,
                include_deposit=args.include_deposit,
            )

    if command in {
        "fuel",
        "yard",
        "crew",
        "csv",
        "event",
        "pass",
        "tariff",
        "locker",
        "service",
        "mooring",
        "credit",
        "winter",
        "trailer",
        "bait-freezer",
        "regatta",
        "deposit",
        "dunning",
        "stack",
        "document",
        "credit-limit",
        "pedestal",
        "brokerage",
        "plan",
        "waste",
        "key",
        "charter",
        "sublet",
        "storm",
        "membership",
        "bank",
        "incident",
        "tender",
        "visitor",
        "actor",
        "survey",
        "parking",
        "claim",
        "comm",
        "quote",
        "inspection",
        "giftcard",
        "loyalty",
        "weather",
        "rental",
        "cleaning",
        "patrol",
        "shop",
        "ice-bait",
        "laundry",
        "fuel-price",
        "tide",
        "budget",
        "asset",
        "dredging",
        "water",
        "buoy",
        "cart",
        "ferry",
        "diving",
        "sail-repair",
        "transport",
        "wifi",
        "engine",
        "rigging",
        "electronics",
        "valeting",
        "pilotage",
        "towage",
        "harbour-dues",
        "salvage",
        "antifouling",
        "carpentry",
        "plumbing",
        "upholstery",
        "shuttle",
        "bike",
        "kayak",
        "fishing",
        "paddleboard",
        "dinghy",
        "tour",
        "boat-show",
        "jetski",
        "parasail",
        "crane",
        "helipad",
        "picnic",
        "ramp",
        "gym",
        "clubhouse",
        "courtesy",
        "observatory",
        "sauna",
        "pool",
        "court",
        "bowling",
        "arcade",
        "library",
        "yoga",
        "coworking",
        "karaoke",
        "hot-tub",
        "recording",
        "water-taxi",
        "outboard",
        "pressure-wash",
        "solar-clean",
        "cinema",
        "kennel",
        "battery-locker",
        "pilates",
        "escape-room",
        "climbing",
        "squash",
        "dance",
        "photo-studio",
        "massage",
        "spinning",
        "martial-arts",
        "boxing",
        "rowing",
        "fencing",
        "archery",
        "badminton",
        "basketball",
        "golf-sim",
        "table-tennis",
        "volleyball",
    }:
        return dispatch_depth(conn, actor, args)
    if command in {"invoice", "meter", "work", "waitlist", "report", "audit"} or key in {
        "export",
        "import",
        "backup",
        "restore",
    }:
        return dispatch_operations(conn, actor, args)

    raise ValidationError("unknown_command", f"unknown command: {key}")
