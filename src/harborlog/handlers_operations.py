"""CLI handlers for billing, operations, reports, and data transfer."""

from __future__ import annotations

import argparse
import os
import sqlite3
from datetime import date
from pathlib import Path

from harborlog import (
    billing,
    contract_billing,
    operations,
    statements,
    transfer,
    utility_billing,
    waitlist,
)
from harborlog.errors import ValidationError
from harborlog.pricing import format_money, parse_money
from harborlog.store import as_int, verify_audit_chain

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


def dispatch_operations(conn: sqlite3.Connection, actor: str, args: argparse.Namespace) -> object:
    command = args.command
    action = args.action
    key = f"{command} {action}".strip()

    if command == "invoice":
        if action == "create":
            return billing.create_invoice(
                conn,
                actor,
                customer_id=args.customer_id,
                due_date=args.due,
                lines=_lines(args.line),
                tax_basis_points=args.tax_basis_points,
            )
        if action == "list":
            return billing.list_invoices(
                conn,
                customer_id=args.customer_id,
                status=args.status,
                overdue_as_of=args.overdue_as_of,
                limit=args.limit,
            )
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

    if command == "meter" and action == "bill":
        return utility_billing.bill_berth_utilities(
            conn,
            actor,
            berth_id=args.berth_id,
            customer_id=args.customer_id,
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
                recurrence_days=args.recurrence_days,
            )
        if action == "queue":
            return operations.work_queue(conn, date.today())
        if action == "sla":
            return operations.sla_report(conn, date.today())
        if action == "recurring":
            return operations.recurring_report(conn, date.today())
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
        targets = {"offer": "offered", "place": "placed", "withdraw": "withdrawn"}
        if action in targets:
            return waitlist.transition_waitlist(conn, actor, args.id, targets[action])

    if command == "report":
        if action == "occupancy":
            return operations.occupancy_report(conn, args.start, args.end)
        if action == "arrears":
            return operations.arrears_report(conn, date.today())
        if action == "revenue":
            return operations.revenue_report(conn)
        if action == "customers":
            return operations.customers_report(conn, limit=args.limit)
        if action == "statement":
            return statements.customer_statement(conn, args.customer_id, date.today())
        if action == "insurance":
            return statements.insurance_alerts(conn, date.today(), within_days=args.within_days)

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
        # The passphrase is read from the environment only: argv would
        # expose it in shell history and the process list.
        passphrase = os.environ.get("MOORWISE_BACKUP_PASSPHRASE") if args.encrypt else None
        if args.encrypt and passphrase is None:
            passphrase = ""
        return transfer.backup_database(conn, args.destination, passphrase)
    if key == "restore":
        return transfer.restore_database(
            args.source, args.destination, os.environ.get("MOORWISE_BACKUP_PASSPHRASE")
        )
    if command == "audit" and action == "list":
        return transfer.list_audit(conn, entity=args.entity, limit=args.limit)
    if command == "audit" and action == "verify":
        return verify_audit_chain(conn)

    raise ValidationError("unknown_command", f"unknown command: {key}")
