"""CLI handlers: Pilotage, towage, harbour dues, salvage, trade jobs, shuttle, bike and kayak hire,
fishing and paddleboards.
"""

from __future__ import annotations

import argparse
import sqlite3

from moorwise import (
    antifouling,
    bikehire,
    carpentry,
    cranes,
    dinghies,
    fishing,
    harbourdues,
    helipads,
    kayaks,
    outboard_motors,
    outboard_reports,
    outboards,
    paddleboards,
    pilotage,
    plumbing,
    pressure,
    salvage,
    shuttle,
    towage,
    upholstery,
    valeting,
    watertaxi,
)
from moorwise.errors import ValidationError
from moorwise.handlers_common import dispatch_route, route

COMMANDS = frozenset(
    {
        "pilotage",
        "towage",
        "harbour-dues",
        "salvage",
        "antifouling",
        "carpentry",
        "upholstery",
        "shuttle",
        "bike",
        "kayak",
        "fishing",
        "paddleboard",
        "dinghy",
        "valeting",
        "plumbing",
        "crane",
        "helipad",
        "water-taxi",
        "outboard",
        "pressure-wash",
    }
)


_ROUTES = {
    ("pilotage", "book"): route(
        pilotage.book_job,
        "@actor",
        vessel_id="vessel",
        customer_id="customer",
        pilot_name="pilot",
        from_location="from_location",
        to_location="to_location",
        scheduled_at="at",
        fee_cents="fee_cents",
    ),
    ("pilotage", "list"): route(pilotage.list_jobs, limit="limit"),
    ("pilotage", "show"): route(pilotage.get_job, "id"),
    ("pilotage", "complete"): route(pilotage.complete_job, "@actor", "id"),
    ("pilotage", "invoice"): route(pilotage.invoice_job, "@actor", job_id="id", due_date="due"),
    ("pilotage", "report"): route(pilotage.pilotage_report),
    ("towage", "book"): route(
        towage.book_job,
        "@actor",
        vessel_id="vessel",
        customer_id="customer",
        tug_name="tug",
        origin="origin",
        destination="destination",
        distance_km="distance_km",
        scheduled_on="date",
        rate_cents_per_km="rate_cents",
    ),
    ("towage", "list"): route(towage.list_jobs, limit="limit"),
    ("towage", "show"): route(towage.get_job, "id"),
    ("towage", "start"): route(towage.start_job, "@actor", "id"),
    ("towage", "deliver"): route(towage.deliver_job, "@actor", "id"),
    ("towage", "invoice"): route(towage.invoice_job, "@actor", job_id="id", due_date="due"),
    ("towage", "overdue"): route(towage.overdue_jobs),
    ("towage", "report"): route(towage.towage_report),
    ("crane", "add"): route(
        cranes.add_crane,
        "@actor",
        code="code",
        name="name",
        capacity_tonnes="capacity_tonnes",
        base_fee_cents="base_fee_cents",
        per_tonne_cents="per_tonne_cents",
    ),
    ("crane", "list"): route(cranes.list_cranes, limit="limit"),
    ("crane", "show"): route(cranes.get_crane, "id"),
    ("crane", "status"): route(cranes.set_crane_status, "@actor", "id", status="status"),
    ("crane", "book"): route(
        cranes.book_lift,
        "@actor",
        crane_id="crane",
        vessel_id="vessel",
        customer_id="customer",
        vessel_weight_kg="weight_kg",
        starts_at="at",
        duration_minutes="duration_minutes",
    ),
    ("crane", "lifts"): route(cranes.list_lifts, limit="limit"),
    ("crane", "show-lift"): route(cranes.get_lift, "id"),
    ("crane", "quote"): route(cranes.lift_quote, "id"),
    ("crane", "start"): route(cranes.start_lift, "@actor", "id"),
    ("crane", "complete"): route(cranes.complete_lift, "@actor", "id"),
    ("crane", "cancel"): route(cranes.cancel_lift, "@actor", "id"),
    ("crane", "invoice"): route(cranes.invoice_lift, "@actor", lift_id="id", due_date="due"),
    ("crane", "overdue"): route(cranes.overdue_lifts),
    ("crane", "report"): route(cranes.crane_report),
    ("helipad", "add"): route(
        helipads.add_pad,
        "@actor",
        code="code",
        name="name",
        max_weight_kg="max_weight_kg",
        landing_cents="landing_cents",
        hourly_cents="hourly_cents",
        max_wind_knots="max_wind_knots",
        max_gust_knots="max_gust_knots",
        min_visibility_m="min_visibility_m",
    ),
    ("helipad", "list"): route(helipads.list_pads, limit="limit"),
    ("helipad", "show"): route(helipads.get_pad, "id"),
    ("helipad", "status"): route(helipads.set_pad_status, "@actor", "id", status="status"),
    ("helipad", "book"): route(
        helipads.book_slot,
        "@actor",
        pad_id="pad",
        customer_id="customer",
        aircraft_registration="registration",
        aircraft_weight_kg="weight_kg",
        passengers="passengers",
        starts_at="at",
        duration_minutes="duration_minutes",
    ),
    ("helipad", "bookings"): route(helipads.list_bookings, limit="limit"),
    ("helipad", "show-booking"): route(helipads.get_booking, "id"),
    ("helipad", "quote"): route(helipads.booking_quote, "id"),
    ("helipad", "weather-check"): route(
        helipads.weather_check,
        "id",
        wind_knots="wind_knots",
        gust_knots="gust_knots",
        visibility_m="visibility_m",
    ),
    ("helipad", "land"): route(
        helipads.land_booking,
        "@actor",
        "id",
        wind_knots="wind_knots",
        gust_knots="gust_knots",
        visibility_m="visibility_m",
        at="at",
    ),
    ("helipad", "depart"): route(helipads.depart_booking, "@actor", "id", at="at"),
    ("helipad", "cancel"): route(helipads.cancel_booking, "@actor", "id"),
    ("helipad", "invoice"): route(
        helipads.invoice_booking, "@actor", booking_id="id", due_date="due"
    ),
    ("helipad", "overdue"): route(helipads.overdue_bookings),
    ("helipad", "report"): route(helipads.helipad_report),
    ("outboard", "add-motor"): route(
        outboard_motors.register_motor,
        "@actor",
        customer_id="customer",
        serial_number="serial",
        make="make",
        model="model",
        model_year="year",
        horsepower_x10="horsepower_x10",
        shaft_length_cm="shaft_cm",
        fuel_type="fuel",
    ),
    ("outboard", "motors"): route(outboard_motors.list_motors, limit="limit"),
    ("outboard", "show-motor"): route(outboard_motors.get_motor, "id"),
    ("outboard", "motor-status"): route(
        outboard_motors.set_motor_status, "@actor", "id", status="status"
    ),
    ("outboard", "schedule-job"): route(
        outboards.schedule_job,
        "@actor",
        motor_id="motor",
        customer_id="customer",
        kind="kind",
        scheduled_on="date",
        promised_on="promised",
        engine_hours="hours",
        labour_cents="labour_cents",
        parts_cents="parts_cents",
        consumables_cents="consumables_cents",
        disposal_cents="disposal_cents",
    ),
    ("outboard", "list"): route(outboards.list_jobs, limit="limit"),
    ("outboard", "show"): route(outboards.get_job, "id"),
    ("outboard", "receive"): route(outboards.receive_job, "@actor", "id", on_date="date"),
    ("outboard", "start"): route(outboards.start_job, "@actor", "id", on_date="date"),
    ("outboard", "ready"): route(outboards.ready_job, "@actor", "id", on_date="date"),
    ("outboard", "collect"): route(outboards.collect_job, "@actor", "id", on_date="date"),
    ("outboard", "cancel"): route(outboards.cancel_job, "@actor", "id"),
    ("outboard", "invoice"): route(outboards.invoice_job, "@actor", job_id="id", due_date="due"),
    ("outboard", "overdue"): route(outboards.overdue_jobs),
    ("outboard", "due"): route(outboard_reports.service_due_report),
    ("outboard", "report"): route(outboard_reports.outboard_report),
    ("harbour-dues", "rate-set"): route(
        harbourdues.set_rate, "@actor", vessel_class="vessel_class", cents_per_gt_per_day="cents"
    ),
    ("harbour-dues", "rates"): route(harbourdues.list_rates, limit="limit"),
    ("harbour-dues", "open-charge"): route(
        harbourdues.open_charge,
        "@actor",
        vessel_id="vessel",
        customer_id="customer",
        vessel_class="vessel_class",
        gross_tonnage="gt",
        arrived_on="arrived",
    ),
    ("harbour-dues", "list"): route(harbourdues.list_charges, limit="limit"),
    ("harbour-dues", "show"): route(harbourdues.get_charge, "id"),
    ("harbour-dues", "close-charge"): route(
        harbourdues.close_charge, "@actor", "id", departed_on="departed"
    ),
    ("harbour-dues", "invoice"): route(
        harbourdues.invoice_charge, "@actor", charge_id="id", due_date="due"
    ),
    ("harbour-dues", "open-charges"): route(harbourdues.open_charges),
    ("harbour-dues", "report"): route(harbourdues.dues_report),
    ("salvage", "open-case"): route(
        salvage.open_case,
        "@actor",
        vessel_id="vessel",
        customer_id="customer",
        incident_on="date",
        description="description",
        vessel_value_cents="value_cents",
        award_bp="award_bp",
    ),
    ("salvage", "list"): route(salvage.list_cases, limit="limit"),
    ("salvage", "show"): route(salvage.get_case, "id"),
    ("salvage", "award"): route(salvage.case_award, "id"),
    ("salvage", "settle"): route(
        salvage.settle_case, "@actor", "id", settled_cents="settled_cents"
    ),
    ("salvage", "invoice"): route(salvage.invoice_case, "@actor", case_id="id", due_date="due"),
    ("salvage", "report"): route(salvage.salvage_report),
    ("upholstery", "receive"): route(
        upholstery.create_job,
        "@actor",
        customer_id="customer",
        vessel_id="vessel",
        item="item",
        fabric="fabric",
        received_on="date",
        quote_cents="quote_cents",
    ),
    ("upholstery", "list"): route(upholstery.list_jobs, limit="limit"),
    ("upholstery", "show"): route(upholstery.get_job, "id"),
    ("upholstery", "start"): route(upholstery.start_job, "@actor", "id"),
    ("upholstery", "ready"): route(
        upholstery.complete_job, "@actor", "id", final_cents="final_cents"
    ),
    ("upholstery", "collect"): route(upholstery.collect_job, "@actor", "id"),
    ("upholstery", "invoice"): route(upholstery.invoice_job, "@actor", job_id="id", due_date="due"),
    ("upholstery", "report"): route(upholstery.upholstery_report, "@today"),
    ("shuttle", "schedule-run"): route(
        shuttle.schedule_run, "@actor", route="route", departs_at="departs", capacity="capacity"
    ),
    ("shuttle", "list"): route(shuttle.list_runs, limit="limit"),
    ("shuttle", "show"): route(shuttle.get_run, "id"),
    ("shuttle", "book"): route(
        shuttle.book_seats, "@actor", run_id="run", passenger_name="passenger", seats="seats"
    ),
    ("shuttle", "bookings"): route(shuttle.list_bookings, limit="limit"),
    ("shuttle", "board"): route(shuttle.board_booking, "@actor", "id"),
    ("shuttle", "depart"): route(shuttle.depart_run, "@actor", "id"),
    ("shuttle", "report"): route(shuttle.shuttle_report),
    ("water-taxi", "add-boat"): route(
        watertaxi.add_boat,
        "@actor",
        code="code",
        name="name",
        capacity="capacity",
        fare_cents="fare_cents",
    ),
    ("water-taxi", "boats"): route(watertaxi.list_boats, limit="limit"),
    ("water-taxi", "show-boat"): route(watertaxi.get_boat, "id"),
    ("water-taxi", "boat-status"): route(watertaxi.set_boat_status, "@actor", "id", "status"),
    ("water-taxi", "reprice"): route(
        watertaxi.reprice_boat, "@actor", "id", fare_cents="fare_cents"
    ),
    ("water-taxi", "schedule"): route(
        watertaxi.schedule_trip,
        "@actor",
        boat_id="boat",
        from_pier="from_pier",
        to_pier="to_pier",
        departs_at="departs",
        duration_minutes="duration_minutes",
    ),
    ("water-taxi", "trips"): route(watertaxi.list_trips, limit="limit"),
    ("water-taxi", "show-trip"): route(watertaxi.get_trip, "id"),
    ("water-taxi", "book"): route(
        watertaxi.book_seats,
        "@actor",
        trip_id="trip",
        passenger_name="passenger",
        seats="seats",
        customer_id="customer",
    ),
    ("water-taxi", "bookings"): route(watertaxi.list_bookings, limit="limit"),
    ("water-taxi", "show-booking"): route(watertaxi.get_booking, "id"),
    ("water-taxi", "board"): route(watertaxi.board_booking, "@actor", "id"),
    ("water-taxi", "cancel-booking"): route(watertaxi.cancel_booking, "@actor", "id"),
    ("water-taxi", "depart"): route(watertaxi.depart_trip, "@actor", "id"),
    ("water-taxi", "complete"): route(watertaxi.complete_trip, "@actor", "id"),
    ("water-taxi", "cancel-trip"): route(watertaxi.cancel_trip, "@actor", "id"),
    ("water-taxi", "invoice"): route(watertaxi.invoice_booking, "@actor", "id", due_date="due"),
    ("water-taxi", "report"): route(watertaxi.taxi_report),
    ("bike", "add"): route(
        bikehire.create_bike, "@actor", code="code", kind="kind", hourly_cents="hourly_cents"
    ),
    ("bike", "list"): route(bikehire.list_bikes, limit="limit"),
    ("bike", "show"): route(bikehire.get_bike, "id"),
    ("bike", "hire"): route(
        bikehire.hire_bike, "@actor", bike_id="bike", customer_id="customer", hired_at="at"
    ),
    ("bike", "hires"): route(bikehire.list_hires, limit="limit"),
    ("bike", "return"): route(bikehire.return_bike, "@actor", "id", returned_at="at"),
    ("bike", "status"): route(bikehire.set_bike_status, "@actor", "id", "status"),
    ("bike", "overdue"): route(bikehire.overdue_hires),
    ("bike", "report"): route(bikehire.bikehire_report),
    ("kayak", "add"): route(
        kayaks.create_kayak, "@actor", code="code", seats="seats", hourly_cents="hourly_cents"
    ),
    ("kayak", "list"): route(kayaks.list_kayaks, limit="limit"),
    ("kayak", "show"): route(kayaks.get_kayak, "id"),
    ("kayak", "hire"): route(
        kayaks.hire_kayak,
        "@actor",
        kayak_id="kayak",
        customer_id="customer",
        lifejackets="lifejackets",
        hired_at="at",
    ),
    ("kayak", "hires"): route(kayaks.list_hires, limit="limit"),
    ("kayak", "return"): route(kayaks.return_kayak, "@actor", "id", returned_at="at"),
    ("kayak", "status"): route(kayaks.set_kayak_status, "@actor", "id", "status"),
    ("kayak", "report"): route(kayaks.kayaks_report),
    ("fishing", "issue"): route(
        fishing.issue_permit,
        "@actor",
        customer_id="customer",
        permit_type="type",
        starts_on="starts",
    ),
    ("fishing", "list"): route(fishing.list_permits, limit="limit"),
    ("fishing", "show"): route(fishing.get_permit, "id"),
    ("fishing", "log-catch"): route(
        fishing.log_catch,
        "@actor",
        permit_id="permit",
        species="species",
        weight_grams="weight_grams",
        caught_on="date",
        released="released",
    ),
    ("fishing", "catches"): route(fishing.list_catches, limit="limit"),
    ("fishing", "revoke"): route(fishing.revoke_permit, "@actor", "id"),
    ("fishing", "report"): route(fishing.fishing_report),
    ("paddleboard", "add"): route(
        paddleboards.create_board, "@actor", code="code", hourly_cents="hourly_cents"
    ),
    ("paddleboard", "list"): route(paddleboards.list_boards, limit="limit"),
    ("paddleboard", "show"): route(paddleboards.get_board, "id"),
    ("paddleboard", "hire"): route(
        paddleboards.hire_board, "@actor", board_id="board", customer_id="customer", hired_at="at"
    ),
    ("paddleboard", "hires"): route(paddleboards.list_hires, limit="limit"),
    ("paddleboard", "return"): route(paddleboards.return_board, "@actor", "id", returned_at="at"),
    ("paddleboard", "status"): route(paddleboards.set_board_status, "@actor", "id", "status"),
    ("paddleboard", "overdue"): route(paddleboards.overdue_hires),
    ("paddleboard", "report"): route(paddleboards.paddleboards_report),
    ("dinghy", "add"): route(
        dinghies.create_dinghy, "@actor", code="code", seats="seats", daily_cents="daily_cents"
    ),
    ("dinghy", "list"): route(dinghies.list_dinghies, limit="limit"),
    ("dinghy", "show"): route(dinghies.get_dinghy, "id"),
    ("dinghy", "book"): route(
        dinghies.book_hire,
        "@actor",
        dinghy_id="dinghy",
        customer_id="customer",
        starts_on="starts",
        ends_on="ends",
    ),
    ("dinghy", "hires"): route(dinghies.list_hires, limit="limit"),
    ("dinghy", "pickup"): route(dinghies.pickup_hire, "@actor", "id"),
    ("dinghy", "return"): route(dinghies.return_hire, "@actor", "id"),
    ("dinghy", "cancel-hire"): route(dinghies.cancel_hire, "@actor", "id"),
    ("dinghy", "status"): route(dinghies.set_dinghy_status, "@actor", "id", "status"),
    ("dinghy", "overdue"): route(dinghies.overdue_hires, "@today"),
    ("dinghy", "report"): route(dinghies.dinghies_report, "@today"),
    ("valeting", "package-add"): route(
        valeting.create_package,
        "@actor",
        code="code",
        name="name",
        price_cents="price_cents",
        hours_x10="hours_x10",
    ),
    ("valeting", "packages"): route(valeting.list_packages, limit="limit"),
    ("valeting", "book"): route(
        valeting.book_job,
        "@actor",
        package_id="package",
        vessel_id="vessel",
        customer_id="customer",
        scheduled_on="date",
    ),
    ("valeting", "list"): route(valeting.list_jobs, limit="limit"),
    ("valeting", "show"): route(valeting.get_job, "id"),
    ("valeting", "complete"): route(valeting.complete_job, "@actor", "id"),
    ("valeting", "invoice"): route(valeting.invoice_job, "@actor", job_id="id", due_date="due"),
    ("valeting", "overdue"): route(valeting.overdue_jobs),
    ("valeting", "report"): route(valeting.valeting_report),
    ("pressure-wash", "add-unit"): route(
        pressure.create_unit,
        "@actor",
        code="code",
        name="name",
        max_pressure_bar="max_pressure_bar",
        flow_litres_per_minute="flow_litres_per_minute",
        setup_cents="setup_cents",
        detergent_cents_per_litre="detergent_cents_per_litre",
    ),
    ("pressure-wash", "units"): route(pressure.list_units, limit="limit"),
    ("pressure-wash", "show-unit"): route(pressure.get_unit, "id"),
    ("pressure-wash", "unit-status"): route(
        pressure.set_unit_status, "@actor", "id", status="status"
    ),
    ("pressure-wash", "reprice"): route(
        pressure.reprice_unit,
        "@actor",
        "id",
        setup_cents="setup_cents",
        detergent_cents_per_litre="detergent_cents_per_litre",
    ),
    ("pressure-wash", "quote"): route(
        pressure.quote_job,
        unit_id="unit",
        surface="surface",
        area_m2_x10="area_m2_x10",
        pressure_bar="pressure_bar",
        detergent_litres_x10="detergent_litres_x10",
    ),
    ("pressure-wash", "book"): route(
        pressure.book_job,
        "@actor",
        unit_id="unit",
        vessel_id="vessel",
        customer_id="customer",
        surface="surface",
        area_m2_x10="area_m2_x10",
        pressure_bar="pressure_bar",
        detergent_litres_x10="detergent_litres_x10",
        starts_at="starts",
        ends_at="ends",
    ),
    ("pressure-wash", "list"): route(pressure.list_jobs, limit="limit"),
    ("pressure-wash", "show"): route(pressure.get_job, "id"),
    ("pressure-wash", "start"): route(pressure.start_job, "@actor", "id"),
    ("pressure-wash", "complete"): route(
        pressure.complete_job,
        "@actor",
        "id",
        water_litres="water_litres",
        detergent_used_litres_x10="detergent_used_litres_x10",
    ),
    ("pressure-wash", "cancel"): route(pressure.cancel_job, "@actor", "id"),
    ("pressure-wash", "invoice"): route(
        pressure.invoice_job, "@actor", job_id="id", due_date="due"
    ),
    ("pressure-wash", "overdue"): route(pressure.overdue_jobs),
    ("pressure-wash", "report"): route(pressure.pressure_report),
}


def dispatch_jobs(conn: sqlite3.Connection, actor: str, args: argparse.Namespace) -> object:
    command = args.command
    action = args.action
    routed, payload = dispatch_route(_ROUTES, conn, actor, args)
    if routed:
        return payload

    if command in ("antifouling", "carpentry", "plumbing"):
        module = {
            "antifouling": antifouling,
            "carpentry": carpentry,
            "plumbing": plumbing,
        }[command]
        if action == "schedule-job":
            if command == "antifouling":
                return antifouling.schedule_job(
                    conn,
                    actor,
                    vessel_id=args.vessel,
                    customer_id=args.customer,
                    scheduled_on=args.date,
                    coats=args.coats,
                    paint_litres_x10=args.paint_x10,
                    price_cents=args.price_cents,
                )
            if command == "carpentry":
                return carpentry.schedule_job(
                    conn,
                    actor,
                    vessel_id=args.vessel,
                    customer_id=args.customer,
                    description=args.description,
                    scheduled_on=args.date,
                    labour_cents=args.labour_cents,
                    materials_cents=args.materials_cents,
                )
            return plumbing.schedule_job(
                conn,
                actor,
                vessel_id=args.vessel,
                customer_id=args.customer,
                kind=args.kind,
                scheduled_on=args.date,
                price_cents=args.price_cents,
                urgent=args.urgent,
            )
        if action == "list":
            return module.list_jobs(conn, limit=args.limit)
        if action == "show":
            return module.get_job(conn, args.id)
        if action == "complete":
            return module.complete_job(conn, actor, args.id)
        if action == "invoice":
            return module.invoice_job(conn, actor, job_id=args.id, due_date=args.due)
        if action == "overdue":
            return module.overdue_jobs(conn)
        if action == "report":
            report = {
                "antifouling": antifouling.antifouling_report,
                "carpentry": carpentry.carpentry_report,
                "plumbing": plumbing.plumbing_report,
            }[command]
            return report(conn)

    if command == "fishing":
        if action == "check-permit":
            return fishing.check_permit(conn, args.id, args.date or None)
        if action == "expire":
            return fishing.expire_permits(conn, actor, args.date or None)

    raise ValidationError("unknown_command", f"unknown command: {command} {action}")
