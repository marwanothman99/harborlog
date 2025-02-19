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

MAX_CSV_BYTES = 64 * 1024 * 1024


COMMANDS = frozenset(
    {
        "fuel-price",
        "tide",
        "budget",
        "asset",
        "dredging",
        "water",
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


def dispatch_harbour(conn: sqlite3.Connection, actor: str, args: argparse.Namespace) -> object:
    command = args.command
    action = args.action

    if command == "fuel-price":
        if action == "set":
            return fuelprices.set_price(
                conn,
                actor,
                fuel_type=args.type,
                price_cents_per_litre=args.price_cents,
                effective_on=args.effective,
            )
        if action == "list":
            return fuelprices.list_prices(conn, limit=args.limit)
        if action == "on":
            result = fuelprices.price_on(conn, args.type, date.fromisoformat(args.date))
            return result if result is not None else {"price": None}
        if action == "report":
            return fuelprices.price_change_report(conn)

    if command == "tide":
        if action == "record":
            return tides.record_event(
                conn,
                actor,
                event_at=args.at,
                kind=args.kind,
                height_cm=args.height_cm,
            )
        if action == "list":
            return tides.list_events(conn, limit=args.limit)
        if action == "next":
            result = tides.next_tide(conn, datetime.fromisoformat(args.after))
            return result if result is not None else {"next": None}
        if action == "range":
            return tides.tidal_range(conn, date.fromisoformat(args.date))
        if action == "report":
            return tides.tides_report(conn)

    if command == "budget":
        if action == "set":
            return budgets.set_budget(
                conn,
                actor,
                category=args.category,
                month=args.month,
                budgeted_cents=args.budgeted_cents,
            )
        if action == "list":
            return budgets.list_budgets(conn, limit=args.limit)
        if action == "expense":
            return budgets.record_expense(
                conn,
                actor,
                category=args.category,
                spent_on=args.date,
                amount_cents=args.amount_cents,
                description=args.description,
            )
        if action == "expenses":
            return budgets.list_expenses(conn, limit=args.limit)
        if action == "actual":
            return budgets.budget_vs_actual(conn, args.month)
        if action == "overspent":
            return budgets.overspent_categories(conn, args.month)
        if action == "yearly":
            return budgets.yearly_summary(conn, args.year)

    if command == "asset":
        if action == "register":
            return assets.register_asset(
                conn,
                actor,
                code=args.code,
                name=args.name,
                category=args.category,
                purchased_on=args.purchased,
                cost_cents=args.cost_cents,
                useful_life_months=args.life_months,
                salvage_cents=args.salvage_cents,
            )
        if action == "list":
            return assets.list_assets(conn, limit=args.limit)
        if action == "show":
            return assets.get_asset(conn, args.id)
        if action == "book-value":
            return {
                "asset_id": args.id,
                "book_value_cents": assets.book_value(conn, args.id, args.date),
            }
        if action == "schedule":
            return assets.depreciation_schedule(conn, args.id)
        if action == "dispose":
            return assets.dispose_asset(conn, actor, args.id, args.date)
        if action == "report":
            return assets.assets_report(conn)

    if command == "dredging":
        if action == "project-add":
            return dredging.create_project(
                conn,
                actor,
                name=args.name,
                area=args.area,
                planned_volume_m3=args.planned_m3,
                budget_cents=args.budget_cents,
                starts_on=args.starts,
            )
        if action == "list":
            return dredging.list_projects(conn, limit=args.limit)
        if action == "show":
            return dredging.get_project(conn, args.id)
        if action == "start":
            return dredging.start_project(conn, actor, args.id)
        if action == "log":
            return dredging.log_dredging(
                conn,
                actor,
                project_id=args.project,
                logged_on=args.date,
                volume_m3=args.volume_m3,
                cost_cents=args.cost_cents,
            )
        if action == "logs":
            return dredging.list_logs(conn, limit=args.limit)
        if action == "complete":
            return dredging.complete_project(conn, actor, args.id, force=args.force)
        if action == "cancel":
            return dredging.cancel_project(conn, actor, args.id)
        if action == "report":
            return dredging.dredging_report(conn)

    if command == "water":
        if action == "record":
            return waterquality.record_sample(
                conn,
                actor,
                sampled_at=args.at,
                location=args.location,
                ph_x100=args.ph_x100,
                dissolved_oxygen_x10=args.do_x10,
                turbidity_ntu_x10=args.turbidity_x10,
                ecoli_cfu=args.ecoli,
                temperature_c_x10=args.temp_x10,
            )
        if action == "list":
            return waterquality.list_samples(conn, limit=args.limit)
        if action == "show":
            return waterquality.get_sample(conn, args.id)
        if action == "monthly":
            return waterquality.monthly_report(conn, args.month)
        if action == "alerts":
            return waterquality.alerts(conn)

    if command == "cart":
        if action == "add":
            return carts.create_cart(conn, actor, code=args.code)
        if action == "list":
            return carts.list_carts(conn, limit=args.limit)
        if action == "show":
            return carts.get_cart(conn, args.id)
        if action == "checkout":
            return carts.checkout_cart(
                conn,
                actor,
                cart_id=args.cart,
                customer_id=args.customer,
                checked_out_at=args.at,
            )
        if action == "checkouts":
            return carts.list_checkouts(conn, limit=args.limit)
        if action == "return":
            return carts.return_cart(conn, actor, args.id, returned_at=args.at)
        if action == "lost":
            return carts.mark_lost(conn, actor, args.id)
        if action == "overdue":
            return carts.overdue_checkouts(conn)
        if action == "report":
            return carts.carts_report(conn)

    if command == "ferry":
        if action == "route-add":
            return ferries.create_route(
                conn,
                actor,
                code=args.code,
                origin=args.origin,
                destination=args.destination,
                capacity=args.capacity,
                fare_cents=args.fare_cents,
            )
        if action == "routes":
            return ferries.list_routes(conn, limit=args.limit)
        if action == "schedule-trip":
            return ferries.schedule_trip(
                conn,
                actor,
                route_id=args.route,
                departs_at=args.departs,
            )
        if action == "trips":
            return ferries.list_trips(conn, limit=args.limit)
        if action == "show":
            return ferries.get_trip(conn, args.id)
        if action == "book":
            return ferries.book_ticket(
                conn,
                actor,
                trip_id=args.trip,
                passenger_name=args.passenger,
                seats=args.seats,
            )
        if action == "tickets":
            return ferries.list_tickets(conn, limit=args.limit)
        if action == "board":
            return ferries.board_ticket(conn, actor, args.id)
        if action == "depart":
            return ferries.depart_trip(conn, actor, args.id)
        if action == "complete":
            return ferries.complete_trip(conn, actor, args.id)
        if action == "cancel":
            return ferries.cancel_trip(conn, actor, args.id)
        if action == "report":
            return ferries.ferry_report(conn)

    if command == "diving":
        if action == "schedule-job":
            return diving.schedule_job(
                conn,
                actor,
                vessel_id=args.vessel,
                customer_id=args.customer,
                kind=args.kind,
                scheduled_on=args.date,
                price_cents=args.price_cents,
            )
        if action == "list":
            return diving.list_jobs(conn, limit=args.limit)
        if action == "show":
            return diving.get_job(conn, args.id)
        if action == "complete":
            return diving.complete_job(conn, actor, args.id)
        if action == "invoice":
            return diving.invoice_job(conn, actor, job_id=args.id, due_date=args.due)
        if action == "overdue":
            return diving.overdue_jobs(conn)
        if action == "report":
            return diving.diving_report(conn)

    if command == "sail-repair":
        if action == "receive":
            return sailrepair.create_job(
                conn,
                actor,
                customer_id=args.customer,
                vessel_id=args.vessel,
                sail_type=args.type,
                received_on=args.date,
                quote_cents=args.quote_cents,
            )
        if action == "list":
            return sailrepair.list_jobs(conn, limit=args.limit)
        if action == "show":
            return sailrepair.get_job(conn, args.id)
        if action == "start":
            return sailrepair.start_job(conn, actor, args.id)
        if action == "ready":
            return sailrepair.complete_job(conn, actor, args.id, final_cents=args.final_cents)
        if action == "collect":
            return sailrepair.collect_job(conn, actor, args.id)
        if action == "invoice":
            return sailrepair.invoice_job(conn, actor, job_id=args.id, due_date=args.due)
        if action == "report":
            return sailrepair.sail_repair_report(conn, date.today())

    if command == "transport":
        if action == "book":
            return transport.book_job(
                conn,
                actor,
                vessel_id=args.vessel,
                customer_id=args.customer,
                origin=args.origin,
                destination=args.destination,
                distance_km=args.distance_km,
                scheduled_on=args.date,
                rate_cents_per_km=args.rate_cents,
            )
        if action == "list":
            return transport.list_jobs(conn, limit=args.limit)
        if action == "show":
            return transport.get_job(conn, args.id)
        if action == "start":
            return transport.start_job(conn, actor, args.id)
        if action == "deliver":
            return transport.deliver_job(conn, actor, args.id)
        if action == "invoice":
            return transport.invoice_job(conn, actor, job_id=args.id, due_date=args.due)
        if action == "report":
            return transport.transport_report(conn)

    if command == "wifi":
        if action == "plan-add":
            return wifi.create_plan(
                conn,
                actor,
                code=args.code,
                days=args.days,
                price_cents=args.price_cents,
                data_mb=args.data_mb,
            )
        if action == "plans":
            return wifi.list_plans(conn, limit=args.limit)
        if action == "issue":
            return wifi.issue_voucher(
                conn,
                actor,
                plan_id=args.plan,
                issued_on=args.date,
                customer_id=args.customer,
                code=args.code,
            )
        if action == "list":
            return wifi.list_vouchers(conn, limit=args.limit)
        if action == "show":
            return wifi.get_voucher(conn, args.id)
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
        if action == "revoke":
            return wifi.revoke_voucher(conn, actor, args.id)
        if action == "expire":
            return wifi.expire_vouchers(conn, actor, args.date or None)
        if action == "report":
            return wifi.wifi_report(conn)

    if command == "engine":
        if action == "schedule-job":
            return engines.schedule_job(
                conn,
                actor,
                vessel_id=args.vessel,
                customer_id=args.customer,
                kind=args.kind,
                scheduled_on=args.date,
                engine_hours=args.hours,
                labour_cents=args.labour_cents,
                parts_cents=args.parts_cents,
            )
        if action == "list":
            return engines.list_jobs(conn, limit=args.limit)
        if action == "show":
            return engines.get_job(conn, args.id)
        if action == "complete":
            return engines.complete_job(conn, actor, args.id)
        if action == "invoice":
            return engines.invoice_job(conn, actor, job_id=args.id, due_date=args.due)
        if action == "overdue":
            return engines.overdue_jobs(conn)
        if action == "due":
            return engines.service_due_report(conn)
        if action == "report":
            return engines.engines_report(conn)

    if command == "rigging":
        if action == "schedule-job":
            return rigging.schedule_job(
                conn,
                actor,
                vessel_id=args.vessel,
                customer_id=args.customer,
                kind=args.kind,
                scheduled_on=args.date,
                price_cents=args.price_cents,
            )
        if action == "list":
            return rigging.list_jobs(conn, limit=args.limit)
        if action == "show":
            return rigging.get_job(conn, args.id)
        if action == "add-item":
            return rigging.add_item(
                conn,
                actor,
                job_id=args.job,
                description=args.description,
                quantity=args.quantity,
                unit_cents=args.unit_cents,
            )
        if action == "items":
            return rigging.list_items(conn, job_id=args.id, limit=args.limit)
        if action == "complete":
            return rigging.complete_job(conn, actor, args.id)
        if action == "invoice":
            return rigging.invoice_job(conn, actor, job_id=args.id, due_date=args.due)
        if action == "overdue":
            return rigging.overdue_jobs(conn)
        if action == "report":
            return rigging.rigging_report(conn)

    if command == "electronics":
        if action == "schedule-job":
            return electronics.schedule_job(
                conn,
                actor,
                vessel_id=args.vessel,
                customer_id=args.customer,
                device=args.device,
                kind=args.kind,
                scheduled_on=args.date,
                price_cents=args.price_cents,
            )
        if action == "list":
            return electronics.list_jobs(conn, limit=args.limit)
        if action == "show":
            return electronics.get_job(conn, args.id)
        if action == "complete":
            return electronics.complete_job(conn, actor, args.id)
        if action == "warranty":
            return electronics.warranty_check(conn, args.id)
        if action == "invoice":
            return electronics.invoice_job(conn, actor, job_id=args.id, due_date=args.due)
        if action == "overdue":
            return electronics.overdue_jobs(conn)
        if action == "report":
            return electronics.electronics_report(conn)

    raise ValidationError("unknown_command", f"unknown command: {command} {action}")
