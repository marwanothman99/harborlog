"""CLI handlers: parse-shaped arguments in, domain call, payload out.

Each handler returns the payload to render. Negative answers raise typed
errors; the CLI maps them to the documented exit statuses.
"""

from __future__ import annotations

import argparse
import os
import sqlite3
from datetime import date
from pathlib import Path

from moorwise import (
    billing,
    bookings,
    contract_billing,
    operations,
    registry,
    transfer,
    waitlist,
)
from moorwise.errors import ValidationError
from moorwise.pricing import format_money, parse_money
from moorwise.store import as_int, integrity_ok

MAX_IMPORT_BYTES = 64 * 1024 * 1024


def _lines(raw_lines: list[str]) -> list[tuple[str, int, int]]:
    lines: list[tuple[str, int, int]] = []
    for raw in raw_lines:
        parts = raw.rsplit(":", 2)
        if len(parts) != 3:
            raise ValidationError(
                "invalid_invoice_line",
                f"line must be 'description:quantity:unit_cents': {raw!r}",
            )
        description, quantity, unit = parts
        try:
            lines.append((description, int(quantity), int(unit)))
        except ValueError:
            raise ValidationError(
                "invalid_invoice_line",
                f"quantity and unit_cents must be integers: {raw!r}",
            ) from None
    return lines


def dispatch(conn: sqlite3.Connection, actor: str, args: argparse.Namespace) -> object:
    command = args.command
    action = args.action
    key = f"{command} {action}".strip()

    if key == "init":
        return {"database": args.db, "integrity": "ok" if integrity_ok(conn) else "failed"}
    if key == "doctor":
        tables = conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type = 'table'").fetchone()[
            0
        ]
        return {"integrity": "ok" if integrity_ok(conn) else "failed", "tables": tables}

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
        if action == "show":
            return registry.get_customer(conn, args.id)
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
        if action == "show":
            return registry.get_vessel(conn, args.id)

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
        if action == "show":
            return registry.get_berth(conn, args.id)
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
        if action == "show":
            return bookings.get_reservation(conn, args.id)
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
            return bookings.create_contract(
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
            return bookings.list_contracts(conn, status=args.status, limit=args.limit)
        if action == "show":
            return bookings.get_contract(conn, args.id)
        targets = {"activate": "active", "end": "ended", "terminate": "terminated"}
        if action in targets:
            return bookings.transition_contract(conn, actor, args.id, targets[action])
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

    if command == "invoice":
        if action == "create":
            return billing.create_invoice(
                conn,
                actor,
                customer_id=args.customer_id,
                due_date=args.due,
                lines=_lines(args.line),
            )
        if action == "list":
            return billing.list_invoices(
                conn,
                customer_id=args.customer_id,
                status=args.status,
                overdue_as_of=args.overdue_as_of,
                limit=args.limit,
            )
        if action == "show":
            return billing.get_invoice(conn, args.id)
        if action == "issue":
            return billing.issue_invoice(conn, actor, args.id, args.date)
        if action == "void":
            return billing.void_invoice(conn, actor, args.id, args.reason)
        if action == "pay":
            if bool(args.amount) == bool(args.amount_cents):
                raise ValidationError(
                    "invalid_amount",
                    "give exactly one of --amount-cents and --amount",
                )
            amount_cents = parse_money(args.amount) if args.amount else args.amount_cents
            paid = billing.record_payment(
                conn,
                actor,
                invoice_id=args.id,
                amount_cents=amount_cents,
                method=args.method,
                received_date=args.date,
                reference=args.reference,
            )
            paid["paid"] = format_money(as_int(paid["paid_cents"]))
            return paid
        if action == "late-fee":
            return contract_billing.invoice_late_fee(
                conn,
                actor,
                invoice_id=args.id,
                today=date.today(),
                monthly_basis_points=args.monthly_basis_points,
                grace_days=args.grace_days,
            )
        if action == "split":
            return contract_billing.split_draft_invoice(
                conn,
                actor,
                invoice_id=args.id,
                customer_ids=args.customer_id,
                weights=args.weight,
                due_date=args.due,
            )

    if command == "meter" and action == "record":
        return billing.record_meter_reading(
            conn,
            actor,
            berth_id=args.berth_id,
            utility=args.utility,
            reading=args.reading,
            reading_date=args.date,
        )

    if command == "work":
        if action == "create":
            return operations.create_work_order(
                conn,
                actor,
                title=args.title,
                berth_id=args.berth_id,
                vessel_id=args.vessel_id,
                description=args.description,
                priority=args.priority,
                assignee=args.assignee,
                due_date=args.due,
                estimated_cents=args.estimated_cents,
            )
        if action == "queue":
            return operations.work_queue(conn, date.today())
        if action == "sla":
            return operations.sla_report(conn, date.today())
        if action == "recurring":
            return operations.recurring_report(conn, date.today())
        if action == "show":
            return operations.get_work_order(conn, args.id)
        targets = {
            "start": "in_progress",
            "block": "blocked",
            "reopen": "open",
            "done": "done",
            "cancel": "cancelled",
        }
        if action in targets:
            return operations.transition_work_order(
                conn,
                actor,
                args.id,
                targets[action],
                actual_cents=args.actual_cents,
            )

    if command == "waitlist":
        if action == "join":
            return waitlist.join_waitlist(
                conn,
                actor,
                vessel_id=args.vessel_id,
                desired_start=args.start,
                desired_end=args.end,
                needs_power=args.power,
                needs_water=args.water,
            )
        if action == "matches":
            return waitlist.waitlist_matches(conn, args.id)

    if command == "report":
        if action == "occupancy":
            return operations.occupancy_report(conn, args.start, args.end)
        if action == "arrears":
            return operations.arrears_report(conn, date.today())
        if action == "revenue":
            return operations.revenue_report(conn)
        if action == "customers":
            return operations.customers_report(conn, limit=args.limit)

    if key == "export":
        text = transfer.export_json(conn)
        if args.out:
            out_path = Path(args.out)
            out_path.write_text(text, encoding="utf-8")
            # The export holds customer contact details and payment history,
            # so it gets the same 0600 treatment as the database itself.
            os.chmod(out_path, 0o600)
            return {"exported_to": args.out, "bytes": len(text.encode())}
        return transfer.export_data(conn)
    if key == "import":
        import_path = Path(args.file)
        if import_path.stat().st_size > MAX_IMPORT_BYTES:
            raise ValidationError(
                "import_too_large",
                f"import file exceeds {MAX_IMPORT_BYTES} bytes; "
                "restore a backup for data at that scale",
            )
        text = import_path.read_text(encoding="utf-8")
        return {"imported": transfer.import_json(conn, actor, text)}
    if key == "backup":
        return transfer.backup_database(conn, args.destination)
    if key == "restore":
        return transfer.restore_database(args.source, args.destination)
    if command == "audit" and action == "list":
        return transfer.list_audit(conn, entity=args.entity, limit=args.limit)

    raise ValidationError("unknown_command", f"unknown command: {key}")
