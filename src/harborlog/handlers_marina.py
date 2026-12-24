"""CLI handlers: Fuel dock, yard, crew, events, passes, tariffs, lockers, services and moorings."""

from __future__ import annotations

import argparse
import os
import sqlite3
from pathlib import Path

from harborlog import (
    crew,
    csv_io,
    events,
    fuel,
    lockers,
    moorings,
    passes,
    services,
    tariffs,
    yard,
)
from harborlog.errors import ValidationError
from harborlog.handlers_common import UNROUTED, dispatch_route, route, route_commands
from harborlog.validate import parse_date

MAX_CSV_BYTES = 64 * 1024 * 1024


def _write_csv(text: str, out: str) -> object:
    if not out:
        return {"csv": text}
    path = Path(out)
    path.write_text(text, encoding="utf-8")
    os.chmod(path, 0o600)
    return {"exported_to": out, "bytes": len(text.encode())}


_ROUTES = {
    ("fuel", "tank-add"): route(
        fuel.create_tank,
        "@actor",
        same="code fuel_type capacity_litres reorder_litres initial_litres",
    ),
    ("fuel", "tank-list"): route(fuel.list_tanks, same="limit"),
    ("fuel", "status"): route(fuel.fuel_status),
    ("fuel", "deliver"): route(
        fuel.record_delivery,
        "@actor",
        same="tank_id litres unit_cost_cents supplier delivered_on:date",
    ),
    ("fuel", "sell"): route(
        fuel.record_sale, "@actor", same="tank_id vessel_id litres unit_cents sold_on:date"
    ),
    ("fuel", "invoice-sale"): route(fuel.invoice_sale, "@actor", same="sale_id:id due_date:due"),
    ("fuel", "report"): route(fuel.sales_report),
    ("yard", "space-add"): route(yard.create_space, "@actor", same="code length_cm beam_cm"),
    ("yard", "space-list"): route(yard.list_spaces, same="limit"),
    ("yard", "space-status"): route(yard.set_space_status, "@actor", "id", "status"),
    ("yard", "schedule"): route(
        yard.schedule_haul_out,
        "@actor",
        same="vessel_id space_id daily_cents lift_on:lift launch_on:launch",
    ),
    ("yard", "list"): route(yard.list_haul_outs, same="limit"),
    ("yard", "show"): route(yard.get_haul_out, "id"),
    ("yard", "invoice"): route(yard.invoice_haul_out, "@actor", same="haul_id:id due_date:due"),
    ("yard", "report"): route(yard.yard_report, "@today"),
    ("crew", "staff-add"): route(crew.create_staff, "@actor", same="name email role hourly_cents"),
    ("crew", "staff-list"): route(crew.list_staff, same="limit"),
    ("crew", "staff-status"): route(crew.set_staff_status, "@actor", "id", "status"),
    ("crew", "shift"): route(
        crew.schedule_shift, "@actor", same="staff_id starts_at:starts ends_at:ends"
    ),
    ("crew", "shift-list"): route(crew.list_shifts, same="limit"),
    ("crew", "weekly"): route(crew.weekly_hours, "week_start"),
    ("crew", "payroll"): route(crew.payroll_report, "start", "end"),
    ("event", "venue-add"): route(
        events.create_venue, "@actor", same="code name capacity hourly_cents"
    ),
    ("event", "venue-list"): route(events.list_venues, same="limit"),
    ("event", "venue-status"): route(events.set_venue_status, "@actor", "id", "status"),
    ("event", "book"): route(
        events.book_event,
        "@actor",
        same="venue_id customer_id title guests starts_at:starts ends_at:ends",
    ),
    ("event", "list"): route(events.list_events, same="limit"),
    ("event", "show"): route(events.get_event, "id"),
    ("event", "invoice"): route(events.invoice_event, "@actor", same="event_id:id due_date:due"),
    ("event", "report"): route(events.events_report),
    ("pass", "issue"): route(
        passes.issue_pass,
        "@actor",
        same="customer_id kind plate valid_from valid_to holder_name:holder",
    ),
    ("pass", "list"): route(passes.list_passes, same="limit"),
    ("pass", "show"): route(passes.get_pass, "id"),
    ("pass", "revoke"): route(passes.revoke_pass, "@actor", "id"),
    ("pass", "check"): route(passes.check_pass, same="pass_id:id on_date:date"),
    ("pass", "report"): route(passes.passes_report, "@today"),
    ("tariff", "add"): route(
        tariffs.create_rate,
        "@actor",
        same="name multiplier_basis_points starts_on:starts ends_on:ends",
    ),
    ("tariff", "list"): route(tariffs.list_rates, same="limit"),
    ("tariff", "delete"): route(tariffs.delete_rate, "@actor", "id"),
    ("locker", "add"): route(
        lockers.create_locker, "@actor", same="code kind monthly_cents size_label:size"
    ),
    ("locker", "list"): route(lockers.list_lockers, same="limit"),
    ("locker", "status"): route(lockers.set_locker_status, "@actor", "id", "status"),
    ("locker", "rent"): route(
        lockers.rent_locker, "@actor", same="locker_id customer_id starts_on:starts ends_on:ends"
    ),
    ("locker", "rentals"): route(lockers.list_rentals, same="limit"),
    ("locker", "end"): route(lockers.end_rental, "@actor", "id"),
    ("locker", "cancel"): route(lockers.cancel_rental, "@actor", "id"),
    ("locker", "invoice"): route(
        lockers.invoice_rental_months, "@actor", same="rental_id:id months due_date:due"
    ),
    ("locker", "report"): route(lockers.lockers_report, "@today"),
    ("service", "book"): route(
        services.book_service,
        "@actor",
        same="kind customer_id vessel_id units unit_cents scheduled_at:at",
    ),
    ("service", "list"): route(services.list_services, same="limit"),
    ("service", "show"): route(services.get_service, "id"),
    ("service", "invoice"): route(
        services.invoice_service, "@actor", same="service_id:id due_date:due"
    ),
    ("service", "report"): route(services.services_report),
    ("mooring", "add"): route(
        moorings.create_mooring,
        "@actor",
        same="code max_length_cm max_weight_kg nightly_cents last_inspected_on:inspected",
    ),
    ("mooring", "list"): route(moorings.list_moorings, same="limit"),
    ("mooring", "inspect"): route(moorings.record_inspection, "@actor", "id", "date"),
    ("mooring", "status"): route(moorings.set_mooring_status, "@actor", "id", "status"),
    ("mooring", "book"): route(
        moorings.book_mooring,
        "@actor",
        same="mooring_id vessel_id vessel_weight_kg:weight_kg starts_on:starts ends_on:ends",
    ),
    ("mooring", "stays"): route(moorings.list_stays, same="limit"),
    ("mooring", "report"): route(moorings.moorings_report, "@today"),
}


COMMANDS = route_commands(_ROUTES, "csv")


def dispatch_marina(conn: sqlite3.Connection, actor: str, args: argparse.Namespace) -> object:
    command = args.command
    action = args.action
    payload = dispatch_route(_ROUTES, conn, actor, args)
    if payload is not UNROUTED:
        return payload

    if command == "yard":
        targets = {"lift": "in_yard", "launch": "launched", "cancel": "cancelled"}
        if action in targets:
            return yard.transition_haul_out(
                conn, actor, args.id, targets[action], launch_on=args.date
            )

    if command == "crew" and action in ("complete", "cancel-shift"):
        target = "completed" if action == "complete" else "cancelled"
        return crew.transition_shift(conn, actor, args.id, target)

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

    if command == "event" and action in ("cancel", "complete"):
        target = "cancelled" if action == "cancel" else "completed"
        return events.transition_event(conn, actor, args.id, target)

    if command == "tariff" and action == "quote":
        return tariffs.seasonal_quote(
            conn,
            nightly_cents=args.nightly_cents,
            start=parse_date(args.start, "start"),
            end=parse_date(args.end, "end"),
        )

    if command == "service" and action in ("done", "cancel"):
        target = "done" if action == "done" else "cancelled"
        return services.transition_service(conn, actor, args.id, target)

    if command == "mooring" and action in ("occupy", "complete", "cancel"):
        targets = {
            "occupy": "occupied",
            "complete": "completed",
            "cancel": "cancelled",
        }
        return moorings.transition_stay(conn, actor, args.id, targets[action])

    raise ValidationError("unknown_command", f"unknown command: {command} {action}")
