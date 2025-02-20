"""CLI handlers: Fuel dock, yard, crew, events, passes, tariffs, lockers, services and moorings."""

from __future__ import annotations

import argparse
import os
import sqlite3
from pathlib import Path

from moorwise import (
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
from moorwise.errors import ValidationError
from moorwise.handlers_common import dispatch_route, route
from moorwise.validate import parse_date

MAX_CSV_BYTES = 64 * 1024 * 1024


def _write_csv(text: str, out: str) -> object:
    if not out:
        return {"csv": text}
    path = Path(out)
    path.write_text(text, encoding="utf-8")
    os.chmod(path, 0o600)
    return {"exported_to": out, "bytes": len(text.encode())}


COMMANDS = frozenset(
    {"fuel", "yard", "crew", "csv", "event", "pass", "tariff", "locker", "service", "mooring"}
)


_ROUTES = {
    ("fuel", "tank-add"): route(
        fuel.create_tank,
        "@actor",
        code="code",
        fuel_type="fuel_type",
        capacity_litres="capacity_litres",
        reorder_litres="reorder_litres",
        initial_litres="initial_litres",
    ),
    ("fuel", "tank-list"): route(fuel.list_tanks, limit="limit"),
    ("fuel", "status"): route(fuel.fuel_status),
    ("fuel", "deliver"): route(
        fuel.record_delivery,
        "@actor",
        tank_id="tank_id",
        litres="litres",
        unit_cost_cents="unit_cost_cents",
        supplier="supplier",
        delivered_on="date",
    ),
    ("fuel", "sell"): route(
        fuel.record_sale,
        "@actor",
        tank_id="tank_id",
        vessel_id="vessel_id",
        litres="litres",
        unit_cents="unit_cents",
        sold_on="date",
    ),
    ("fuel", "invoice-sale"): route(fuel.invoice_sale, "@actor", sale_id="id", due_date="due"),
    ("fuel", "report"): route(fuel.sales_report),
    ("yard", "space-add"): route(
        yard.create_space, "@actor", code="code", length_cm="length_cm", beam_cm="beam_cm"
    ),
    ("yard", "space-list"): route(yard.list_spaces, limit="limit"),
    ("yard", "space-status"): route(yard.set_space_status, "@actor", "id", "status"),
    ("yard", "schedule"): route(
        yard.schedule_haul_out,
        "@actor",
        vessel_id="vessel_id",
        space_id="space_id",
        lift_on="lift",
        launch_on="launch",
        daily_cents="daily_cents",
    ),
    ("yard", "list"): route(yard.list_haul_outs, limit="limit"),
    ("yard", "show"): route(yard.get_haul_out, "id"),
    ("yard", "invoice"): route(yard.invoice_haul_out, "@actor", haul_id="id", due_date="due"),
    ("yard", "report"): route(yard.yard_report, "@today"),
    ("crew", "staff-add"): route(
        crew.create_staff,
        "@actor",
        name="name",
        email="email",
        role="role",
        hourly_cents="hourly_cents",
    ),
    ("crew", "staff-list"): route(crew.list_staff, limit="limit"),
    ("crew", "staff-status"): route(crew.set_staff_status, "@actor", "id", "status"),
    ("crew", "shift"): route(
        crew.schedule_shift, "@actor", staff_id="staff_id", starts_at="starts", ends_at="ends"
    ),
    ("crew", "shift-list"): route(crew.list_shifts, limit="limit"),
    ("crew", "weekly"): route(crew.weekly_hours, "week_start"),
    ("crew", "payroll"): route(crew.payroll_report, "start", "end"),
    ("event", "venue-add"): route(
        events.create_venue,
        "@actor",
        code="code",
        name="name",
        capacity="capacity",
        hourly_cents="hourly_cents",
    ),
    ("event", "venue-list"): route(events.list_venues, limit="limit"),
    ("event", "venue-status"): route(events.set_venue_status, "@actor", "id", "status"),
    ("event", "book"): route(
        events.book_event,
        "@actor",
        venue_id="venue_id",
        customer_id="customer_id",
        title="title",
        starts_at="starts",
        ends_at="ends",
        guests="guests",
    ),
    ("event", "list"): route(events.list_events, limit="limit"),
    ("event", "show"): route(events.get_event, "id"),
    ("event", "invoice"): route(events.invoice_event, "@actor", event_id="id", due_date="due"),
    ("event", "report"): route(events.events_report),
    ("pass", "issue"): route(
        passes.issue_pass,
        "@actor",
        customer_id="customer_id",
        holder_name="holder",
        kind="kind",
        plate="plate",
        valid_from="valid_from",
        valid_to="valid_to",
    ),
    ("pass", "list"): route(passes.list_passes, limit="limit"),
    ("pass", "show"): route(passes.get_pass, "id"),
    ("pass", "revoke"): route(passes.revoke_pass, "@actor", "id"),
    ("pass", "check"): route(passes.check_pass, pass_id="id", on_date="date"),  # noqa: S106
    ("pass", "report"): route(passes.passes_report, "@today"),
    ("tariff", "add"): route(
        tariffs.create_rate,
        "@actor",
        name="name",
        starts_on="starts",
        ends_on="ends",
        multiplier_basis_points="multiplier_basis_points",
    ),
    ("tariff", "list"): route(tariffs.list_rates, limit="limit"),
    ("tariff", "delete"): route(tariffs.delete_rate, "@actor", "id"),
    ("locker", "add"): route(
        lockers.create_locker,
        "@actor",
        code="code",
        kind="kind",
        size_label="size",
        monthly_cents="monthly_cents",
    ),
    ("locker", "list"): route(lockers.list_lockers, limit="limit"),
    ("locker", "status"): route(lockers.set_locker_status, "@actor", "id", "status"),
    ("locker", "rent"): route(
        lockers.rent_locker,
        "@actor",
        locker_id="locker_id",
        customer_id="customer_id",
        starts_on="starts",
        ends_on="ends",
    ),
    ("locker", "rentals"): route(lockers.list_rentals, limit="limit"),
    ("locker", "end"): route(lockers.end_rental, "@actor", "id"),
    ("locker", "cancel"): route(lockers.cancel_rental, "@actor", "id"),
    ("locker", "invoice"): route(
        lockers.invoice_rental_months, "@actor", rental_id="id", months="months", due_date="due"
    ),
    ("locker", "report"): route(lockers.lockers_report, "@today"),
    ("service", "book"): route(
        services.book_service,
        "@actor",
        kind="kind",
        customer_id="customer_id",
        scheduled_at="at",
        vessel_id="vessel_id",
        units="units",
        unit_cents="unit_cents",
    ),
    ("service", "list"): route(services.list_services, limit="limit"),
    ("service", "show"): route(services.get_service, "id"),
    ("service", "invoice"): route(
        services.invoice_service, "@actor", service_id="id", due_date="due"
    ),
    ("service", "report"): route(services.services_report),
    ("mooring", "add"): route(
        moorings.create_mooring,
        "@actor",
        code="code",
        max_length_cm="max_length_cm",
        max_weight_kg="max_weight_kg",
        nightly_cents="nightly_cents",
        last_inspected_on="inspected",
    ),
    ("mooring", "list"): route(moorings.list_moorings, limit="limit"),
    ("mooring", "inspect"): route(moorings.record_inspection, "@actor", "id", "date"),
    ("mooring", "status"): route(moorings.set_mooring_status, "@actor", "id", "status"),
    ("mooring", "book"): route(
        moorings.book_mooring,
        "@actor",
        mooring_id="mooring_id",
        vessel_id="vessel_id",
        vessel_weight_kg="weight_kg",
        starts_on="starts",
        ends_on="ends",
    ),
    ("mooring", "stays"): route(moorings.list_stays, limit="limit"),
    ("mooring", "report"): route(moorings.moorings_report, "@today"),
}


def dispatch_marina(conn: sqlite3.Connection, actor: str, args: argparse.Namespace) -> object:
    command = args.command
    action = args.action
    routed, payload = dispatch_route(_ROUTES, conn, actor, args)
    if routed:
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
