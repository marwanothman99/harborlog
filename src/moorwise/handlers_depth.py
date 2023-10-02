"""CLI handlers for the fuel dock, yard, crew, and CSV commands."""

from __future__ import annotations

import argparse
import os
import sqlite3
from datetime import date
from pathlib import Path

from moorwise import crew, csv_io, events, fuel, passes, tariffs, yard
from moorwise.errors import ValidationError
from moorwise.validate import parse_date

MAX_CSV_BYTES = 64 * 1024 * 1024


def _write_csv(text: str, out: str) -> object:
    if not out:
        return {"csv": text}
    path = Path(out)
    path.write_text(text, encoding="utf-8")
    os.chmod(path, 0o600)
    return {"exported_to": out, "bytes": len(text.encode())}


def dispatch_depth(conn: sqlite3.Connection, actor: str, args: argparse.Namespace) -> object:
    command = args.command
    action = args.action

    if command == "fuel":
        if action == "tank-add":
            return fuel.create_tank(
                conn,
                actor,
                code=args.code,
                fuel_type=args.fuel_type,
                capacity_litres=args.capacity_litres,
                reorder_litres=args.reorder_litres,
                initial_litres=args.initial_litres,
            )
        if action == "tank-list":
            return fuel.list_tanks(conn)
        if action == "status":
            return fuel.fuel_status(conn)
        if action == "deliver":
            return fuel.record_delivery(
                conn,
                actor,
                tank_id=args.tank_id,
                litres=args.litres,
                unit_cost_cents=args.unit_cost_cents,
                supplier=args.supplier,
                delivered_on=args.date,
            )
        if action == "sell":
            return fuel.record_sale(
                conn,
                actor,
                tank_id=args.tank_id,
                vessel_id=args.vessel_id,
                litres=args.litres,
                unit_cents=args.unit_cents,
                sold_on=args.date,
            )
        if action == "invoice-sale":
            return fuel.invoice_sale(conn, actor, sale_id=args.id, due_date=args.due)
        if action == "report":
            return fuel.sales_report(conn)

    if command == "yard":
        if action == "space-add":
            return yard.create_space(
                conn,
                actor,
                code=args.code,
                length_cm=args.length_cm,
                beam_cm=args.beam_cm,
            )
        if action == "space-list":
            return yard.list_spaces(conn)
        if action == "space-status":
            return yard.set_space_status(conn, actor, args.id, args.status)
        if action == "schedule":
            return yard.schedule_haul_out(
                conn,
                actor,
                vessel_id=args.vessel_id,
                space_id=args.space_id,
                lift_on=args.lift,
                launch_on=args.launch,
                daily_cents=args.daily_cents,
            )
        if action == "list":
            return yard.list_haul_outs(conn)
        if action == "show":
            return yard.get_haul_out(conn, args.id)
        targets = {"lift": "in_yard", "launch": "launched", "cancel": "cancelled"}
        if action in targets:
            return yard.transition_haul_out(
                conn, actor, args.id, targets[action], launch_on=args.date
            )
        if action == "invoice":
            return yard.invoice_haul_out(conn, actor, haul_id=args.id, due_date=args.due)
        if action == "report":
            return yard.yard_report(conn, date.today())

    if command == "crew":
        if action == "staff-add":
            return crew.create_staff(
                conn,
                actor,
                name=args.name,
                email=args.email,
                role=args.role,
                hourly_cents=args.hourly_cents,
            )
        if action == "staff-list":
            return crew.list_staff(conn)
        if action == "staff-status":
            return crew.set_staff_status(conn, actor, args.id, args.status)
        if action == "shift":
            return crew.schedule_shift(
                conn,
                actor,
                staff_id=args.staff_id,
                starts_at=args.starts,
                ends_at=args.ends,
            )
        if action == "shift-list":
            return crew.list_shifts(conn)
        if action in ("complete", "cancel-shift"):
            target = "completed" if action == "complete" else "cancelled"
            return crew.transition_shift(conn, actor, args.id, target)
        if action == "weekly":
            return crew.weekly_hours(conn, args.week_start)
        if action == "payroll":
            return crew.payroll_report(conn, args.start, args.end)

    if command == "csv":
        if action == "export-customers":
            return _write_csv(csv_io.export_customers_csv(conn), args.out)
        if action == "export-berths":
            return _write_csv(csv_io.export_berths_csv(conn), args.out)
        if action in ("import-customers", "import-berths"):
            csv_path = Path(args.file)
            if csv_path.stat().st_size > MAX_CSV_BYTES:
                raise ValidationError(
                    "import_too_large",
                    f"CSV file exceeds {MAX_CSV_BYTES} bytes",
                )
            text = csv_path.read_text(encoding="utf-8")
            importer = (
                csv_io.import_customers_csv
                if action == "import-customers"
                else csv_io.import_berths_csv
            )
            return importer(conn, actor, text)

    if command == "event":
        if action == "venue-add":
            return events.create_venue(
                conn,
                actor,
                code=args.code,
                name=args.name,
                capacity=args.capacity,
                hourly_cents=args.hourly_cents,
            )
        if action == "venue-list":
            return events.list_venues(conn)
        if action == "venue-status":
            return events.set_venue_status(conn, actor, args.id, args.status)
        if action == "book":
            return events.book_event(
                conn,
                actor,
                venue_id=args.venue_id,
                customer_id=args.customer_id,
                title=args.title,
                starts_at=args.starts,
                ends_at=args.ends,
                guests=args.guests,
            )
        if action == "list":
            return events.list_events(conn)
        if action == "show":
            return events.get_event(conn, args.id)
        if action in ("cancel", "complete"):
            target = "cancelled" if action == "cancel" else "completed"
            return events.transition_event(conn, actor, args.id, target)
        if action == "invoice":
            return events.invoice_event(conn, actor, event_id=args.id, due_date=args.due)
        if action == "report":
            return events.events_report(conn)

    if command == "pass":
        if action == "issue":
            return passes.issue_pass(
                conn,
                actor,
                customer_id=args.customer_id,
                holder_name=args.holder,
                kind=args.kind,
                plate=args.plate,
                valid_from=args.valid_from,
                valid_to=args.valid_to,
            )
        if action == "list":
            return passes.list_passes(conn)
        if action == "show":
            return passes.get_pass(conn, args.id)
        if action == "revoke":
            return passes.revoke_pass(conn, actor, args.id)
        if action == "check":
            return passes.check_pass(conn, pass_id=args.id, on_date=args.date)
        if action == "report":
            return passes.passes_report(conn, date.today())

    if command == "tariff":
        if action == "add":
            return tariffs.create_rate(
                conn,
                actor,
                name=args.name,
                starts_on=args.starts,
                ends_on=args.ends,
                multiplier_basis_points=args.multiplier_basis_points,
            )
        if action == "list":
            return tariffs.list_rates(conn)
        if action == "delete":
            return tariffs.delete_rate(conn, actor, args.id)
        if action == "quote":
            return tariffs.seasonal_quote(
                conn,
                nightly_cents=args.nightly_cents,
                start=parse_date(args.start, "start"),
                end=parse_date(args.end, "end"),
            )

    raise ValidationError("unknown_command", f"unknown command: {command} {action}")
