"""CLI handlers: Fuel prices, tides, budgets, assets, dredging, water quality, carts, ferries,
diving, sail repair, transport, wifi and workshop jobs.
"""

from __future__ import annotations

import argparse
import sqlite3
from datetime import date, datetime

from moorwise import (
    assets,
    budgets,
    buoy_work,
    buoys,
    carts,
    diving,
    dredging,
    electronics,
    engines,
    ferries,
    fuelprices,
    rigging,
    sailrepair,
    tides,
    transport,
    waterquality,
    wifi,
)
from moorwise.errors import ValidationError
from moorwise.handlers_common import dispatch_route, route

COMMANDS = frozenset(
    {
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
    }
)


_ROUTES = {
    ("fuel-price", "set"): route(
        fuelprices.set_price,
        "@actor",
        fuel_type="type",
        price_cents_per_litre="price_cents",
        effective_on="effective",
    ),
    ("fuel-price", "list"): route(fuelprices.list_prices, limit="limit"),
    ("fuel-price", "report"): route(fuelprices.price_change_report),
    ("tide", "record"): route(
        tides.record_event, "@actor", event_at="at", kind="kind", height_cm="height_cm"
    ),
    ("tide", "list"): route(tides.list_events, limit="limit"),
    ("tide", "report"): route(tides.tides_report),
    ("budget", "set"): route(
        budgets.set_budget,
        "@actor",
        category="category",
        month="month",
        budgeted_cents="budgeted_cents",
    ),
    ("budget", "list"): route(budgets.list_budgets, limit="limit"),
    ("budget", "expense"): route(
        budgets.record_expense,
        "@actor",
        category="category",
        spent_on="date",
        amount_cents="amount_cents",
        description="description",
    ),
    ("budget", "expenses"): route(budgets.list_expenses, limit="limit"),
    ("budget", "actual"): route(budgets.budget_vs_actual, "month"),
    ("budget", "overspent"): route(budgets.overspent_categories, "month"),
    ("budget", "yearly"): route(budgets.yearly_summary, "year"),
    ("asset", "register"): route(
        assets.register_asset,
        "@actor",
        code="code",
        name="name",
        category="category",
        purchased_on="purchased",
        cost_cents="cost_cents",
        useful_life_months="life_months",
        salvage_cents="salvage_cents",
    ),
    ("asset", "list"): route(assets.list_assets, limit="limit"),
    ("asset", "show"): route(assets.get_asset, "id"),
    ("asset", "schedule"): route(assets.depreciation_schedule, "id"),
    ("asset", "dispose"): route(assets.dispose_asset, "@actor", "id", "date"),
    ("asset", "report"): route(assets.assets_report),
    ("dredging", "project-add"): route(
        dredging.create_project,
        "@actor",
        name="name",
        area="area",
        planned_volume_m3="planned_m3",
        budget_cents="budget_cents",
        starts_on="starts",
    ),
    ("dredging", "list"): route(dredging.list_projects, limit="limit"),
    ("dredging", "show"): route(dredging.get_project, "id"),
    ("dredging", "start"): route(dredging.start_project, "@actor", "id"),
    ("dredging", "log"): route(
        dredging.log_dredging,
        "@actor",
        project_id="project",
        logged_on="date",
        volume_m3="volume_m3",
        cost_cents="cost_cents",
    ),
    ("dredging", "logs"): route(dredging.list_logs, limit="limit"),
    ("dredging", "complete"): route(dredging.complete_project, "@actor", "id", force="force"),
    ("dredging", "cancel"): route(dredging.cancel_project, "@actor", "id"),
    ("dredging", "report"): route(dredging.dredging_report),
    ("water", "record"): route(
        waterquality.record_sample,
        "@actor",
        sampled_at="at",
        location="location",
        ph_x100="ph_x100",
        dissolved_oxygen_x10="do_x10",
        turbidity_ntu_x10="turbidity_x10",
        ecoli_cfu="ecoli",
        temperature_c_x10="temp_x10",
    ),
    ("water", "list"): route(waterquality.list_samples, limit="limit"),
    ("water", "show"): route(waterquality.get_sample, "id"),
    ("water", "monthly"): route(waterquality.monthly_report, "month"),
    ("water", "alerts"): route(waterquality.alerts),
    ("buoy", "add"): route(
        buoys.create_buoy,
        "@actor",
        code="code",
        name="name",
        kind="kind",
        latitude_e6="latitude_e6",
        longitude_e6="longitude_e6",
        light_characteristic="light",
        inspection_interval_days="interval_days",
        installed_on="installed",
    ),
    ("buoy", "list"): route(buoys.list_buoys, limit="limit"),
    ("buoy", "show"): route(buoys.get_buoy, "id"),
    ("buoy", "status"): route(buoys.set_buoy_status, "@actor", "id", "status"),
    ("buoy", "inspect"): route(
        buoys.record_inspection,
        "@actor",
        buoy_id="buoy",
        inspected_on="date",
        inspector="inspector",
        condition="condition",
        light_out="light_out",
        off_position="off_position",
        notes="notes",
        defect_severity="defect_severity",
        defect_description="defect",
    ),
    ("buoy", "inspections"): route(buoys.list_inspections, limit="limit"),
    ("buoy", "defect"): route(
        buoys.report_defect,
        "@actor",
        buoy_id="buoy",
        reported_on="date",
        severity="severity",
        description="description",
    ),
    ("buoy", "defects"): route(buoys.list_defects, limit="limit"),
    ("buoy", "resolve"): route(
        buoys.resolve_defect, "@actor", "id", resolved_on="date", resolution="resolution"
    ),
    ("buoy", "schedule-work"): route(
        buoy_work.schedule_work,
        "@actor",
        buoy_id="buoy",
        kind="kind",
        scheduled_on="date",
        defect_id="defect",
        estimated_cents="estimated_cents",
        notes="notes",
    ),
    ("buoy", "work-jobs"): route(buoy_work.list_work, limit="limit"),
    ("buoy", "start-work"): route(buoy_work.start_work, "@actor", "id"),
    ("buoy", "complete-work"): route(
        buoy_work.complete_work, "@actor", "id", completed_on="date", actual_cents="actual_cents"
    ),
    ("buoy", "cancel-work"): route(buoy_work.cancel_work, "@actor", "id"),
    ("buoy", "overdue"): route(buoy_work.overdue),
    ("buoy", "report"): route(buoy_work.buoys_report),
    ("cart", "add"): route(carts.create_cart, "@actor", code="code"),
    ("cart", "list"): route(carts.list_carts, limit="limit"),
    ("cart", "show"): route(carts.get_cart, "id"),
    ("cart", "checkout"): route(
        carts.checkout_cart, "@actor", cart_id="cart", customer_id="customer", checked_out_at="at"
    ),
    ("cart", "checkouts"): route(carts.list_checkouts, limit="limit"),
    ("cart", "return"): route(carts.return_cart, "@actor", "id", returned_at="at"),
    ("cart", "lost"): route(carts.mark_lost, "@actor", "id"),
    ("cart", "overdue"): route(carts.overdue_checkouts),
    ("cart", "report"): route(carts.carts_report),
    ("ferry", "route-add"): route(
        ferries.create_route,
        "@actor",
        code="code",
        origin="origin",
        destination="destination",
        capacity="capacity",
        fare_cents="fare_cents",
    ),
    ("ferry", "routes"): route(ferries.list_routes, limit="limit"),
    ("ferry", "schedule-trip"): route(
        ferries.schedule_trip, "@actor", route_id="route", departs_at="departs"
    ),
    ("ferry", "trips"): route(ferries.list_trips, limit="limit"),
    ("ferry", "show"): route(ferries.get_trip, "id"),
    ("ferry", "book"): route(
        ferries.book_ticket, "@actor", trip_id="trip", passenger_name="passenger", seats="seats"
    ),
    ("ferry", "tickets"): route(ferries.list_tickets, limit="limit"),
    ("ferry", "board"): route(ferries.board_ticket, "@actor", "id"),
    ("ferry", "depart"): route(ferries.depart_trip, "@actor", "id"),
    ("ferry", "complete"): route(ferries.complete_trip, "@actor", "id"),
    ("ferry", "cancel"): route(ferries.cancel_trip, "@actor", "id"),
    ("ferry", "report"): route(ferries.ferry_report),
    ("diving", "schedule-job"): route(
        diving.schedule_job,
        "@actor",
        vessel_id="vessel",
        customer_id="customer",
        kind="kind",
        scheduled_on="date",
        price_cents="price_cents",
    ),
    ("diving", "list"): route(diving.list_jobs, limit="limit"),
    ("diving", "show"): route(diving.get_job, "id"),
    ("diving", "complete"): route(diving.complete_job, "@actor", "id"),
    ("diving", "invoice"): route(diving.invoice_job, "@actor", job_id="id", due_date="due"),
    ("diving", "overdue"): route(diving.overdue_jobs),
    ("diving", "report"): route(diving.diving_report),
    ("sail-repair", "receive"): route(
        sailrepair.create_job,
        "@actor",
        customer_id="customer",
        vessel_id="vessel",
        sail_type="type",
        received_on="date",
        quote_cents="quote_cents",
    ),
    ("sail-repair", "list"): route(sailrepair.list_jobs, limit="limit"),
    ("sail-repair", "show"): route(sailrepair.get_job, "id"),
    ("sail-repair", "start"): route(sailrepair.start_job, "@actor", "id"),
    ("sail-repair", "ready"): route(
        sailrepair.complete_job, "@actor", "id", final_cents="final_cents"
    ),
    ("sail-repair", "collect"): route(sailrepair.collect_job, "@actor", "id"),
    ("sail-repair", "invoice"): route(
        sailrepair.invoice_job, "@actor", job_id="id", due_date="due"
    ),
    ("sail-repair", "report"): route(sailrepair.sail_repair_report, "@today"),
    ("transport", "book"): route(
        transport.book_job,
        "@actor",
        vessel_id="vessel",
        customer_id="customer",
        origin="origin",
        destination="destination",
        distance_km="distance_km",
        scheduled_on="date",
        rate_cents_per_km="rate_cents",
    ),
    ("transport", "list"): route(transport.list_jobs, limit="limit"),
    ("transport", "show"): route(transport.get_job, "id"),
    ("transport", "start"): route(transport.start_job, "@actor", "id"),
    ("transport", "deliver"): route(transport.deliver_job, "@actor", "id"),
    ("transport", "invoice"): route(transport.invoice_job, "@actor", job_id="id", due_date="due"),
    ("transport", "report"): route(transport.transport_report),
    ("wifi", "plan-add"): route(
        wifi.create_plan,
        "@actor",
        code="code",
        days="days",
        price_cents="price_cents",
        data_mb="data_mb",
    ),
    ("wifi", "plans"): route(wifi.list_plans, limit="limit"),
    ("wifi", "issue"): route(
        wifi.issue_voucher,
        "@actor",
        plan_id="plan",
        issued_on="date",
        customer_id="customer",
        code="code",
    ),
    ("wifi", "list"): route(wifi.list_vouchers, limit="limit"),
    ("wifi", "show"): route(wifi.get_voucher, "id"),
    ("wifi", "revoke"): route(wifi.revoke_voucher, "@actor", "id"),
    ("wifi", "report"): route(wifi.wifi_report),
    ("engine", "schedule-job"): route(
        engines.schedule_job,
        "@actor",
        vessel_id="vessel",
        customer_id="customer",
        kind="kind",
        scheduled_on="date",
        engine_hours="hours",
        labour_cents="labour_cents",
        parts_cents="parts_cents",
    ),
    ("engine", "list"): route(engines.list_jobs, limit="limit"),
    ("engine", "show"): route(engines.get_job, "id"),
    ("engine", "complete"): route(engines.complete_job, "@actor", "id"),
    ("engine", "invoice"): route(engines.invoice_job, "@actor", job_id="id", due_date="due"),
    ("engine", "overdue"): route(engines.overdue_jobs),
    ("engine", "due"): route(engines.service_due_report),
    ("engine", "report"): route(engines.engines_report),
    ("rigging", "schedule-job"): route(
        rigging.schedule_job,
        "@actor",
        vessel_id="vessel",
        customer_id="customer",
        kind="kind",
        scheduled_on="date",
        price_cents="price_cents",
    ),
    ("rigging", "list"): route(rigging.list_jobs, limit="limit"),
    ("rigging", "show"): route(rigging.get_job, "id"),
    ("rigging", "add-item"): route(
        rigging.add_item,
        "@actor",
        job_id="job",
        description="description",
        quantity="quantity",
        unit_cents="unit_cents",
    ),
    ("rigging", "items"): route(rigging.list_items, job_id="id", limit="limit"),
    ("rigging", "complete"): route(rigging.complete_job, "@actor", "id"),
    ("rigging", "invoice"): route(rigging.invoice_job, "@actor", job_id="id", due_date="due"),
    ("rigging", "overdue"): route(rigging.overdue_jobs),
    ("rigging", "report"): route(rigging.rigging_report),
    ("electronics", "schedule-job"): route(
        electronics.schedule_job,
        "@actor",
        vessel_id="vessel",
        customer_id="customer",
        device="device",
        kind="kind",
        scheduled_on="date",
        price_cents="price_cents",
    ),
    ("electronics", "list"): route(electronics.list_jobs, limit="limit"),
    ("electronics", "show"): route(electronics.get_job, "id"),
    ("electronics", "complete"): route(electronics.complete_job, "@actor", "id"),
    ("electronics", "warranty"): route(electronics.warranty_check, "id"),
    ("electronics", "invoice"): route(
        electronics.invoice_job, "@actor", job_id="id", due_date="due"
    ),
    ("electronics", "overdue"): route(electronics.overdue_jobs),
    ("electronics", "report"): route(electronics.electronics_report),
}


def dispatch_harbour(conn: sqlite3.Connection, actor: str, args: argparse.Namespace) -> object:
    command = args.command
    action = args.action
    routed, payload = dispatch_route(_ROUTES, conn, actor, args)
    if routed:
        return payload

    if command == "fuel-price" and action == "on":
        result = fuelprices.price_on(conn, args.type, date.fromisoformat(args.date))
        return result if result is not None else {"price": None}

    if command == "tide":
        if action == "next":
            result = tides.next_tide(conn, datetime.fromisoformat(args.after))
            return result if result is not None else {"next": None}
        if action == "range":
            return tides.tidal_range(conn, date.fromisoformat(args.date))

    if command == "asset" and action == "book-value":
        return {
            "asset_id": args.id,
            "book_value_cents": assets.book_value(conn, args.id, args.date),
        }

    if command == "wifi":
        if action == "check-voucher":
            return wifi.check_voucher(conn, args.code, args.date or None)
        if action == "usage":
            return wifi.record_usage(
                conn,
                actor,
                args.id,
                data_mb=args.data_mb,
                on=args.date or None,
            )
        if action == "expire":
            return wifi.expire_vouchers(conn, actor, args.date or None)

    raise ValidationError("unknown_command", f"unknown command: {command} {action}")
