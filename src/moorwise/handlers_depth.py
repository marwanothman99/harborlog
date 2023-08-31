"""CLI handlers for the fuel dock, yard, crew, and CSV commands."""

from __future__ import annotations

import argparse
import os
import sqlite3
from datetime import date
from pathlib import Path

from moorwise import crew, csv_io, fuel, yard
from moorwise.errors import ValidationError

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

    raise ValidationError("unknown_command", f"unknown command: {command} {action}")
