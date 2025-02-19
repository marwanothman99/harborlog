"""CLI handlers: Pilotage, towage, harbour dues, salvage, trade jobs, shuttle, bike and kayak hire,
fishing and paddleboards.
"""

from __future__ import annotations

import argparse
import sqlite3
from datetime import date

from moorwise import (
    antifouling,
    bikehire,
    carpentry,
    dinghies,
    fishing,
    harbourdues,
    kayaks,
    paddleboards,
    pilotage,
    plumbing,
    salvage,
    shuttle,
    towage,
    upholstery,
    valeting,
)
from moorwise.errors import ValidationError

MAX_CSV_BYTES = 64 * 1024 * 1024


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
    }
)


def dispatch_jobs(conn: sqlite3.Connection, actor: str, args: argparse.Namespace) -> object:
    command = args.command
    action = args.action

    if command == "pilotage":
        if action == "book":
            return pilotage.book_job(
                conn,
                actor,
                vessel_id=args.vessel,
                customer_id=args.customer,
                pilot_name=args.pilot,
                from_location=args.from_location,
                to_location=args.to_location,
                scheduled_at=args.at,
                fee_cents=args.fee_cents,
            )
        if action == "list":
            return pilotage.list_jobs(conn, limit=args.limit)
        if action == "show":
            return pilotage.get_job(conn, args.id)
        if action == "complete":
            return pilotage.complete_job(conn, actor, args.id)
        if action == "invoice":
            return pilotage.invoice_job(conn, actor, job_id=args.id, due_date=args.due)
        if action == "report":
            return pilotage.pilotage_report(conn)

    if command == "towage":
        if action == "book":
            return towage.book_job(
                conn,
                actor,
                vessel_id=args.vessel,
                customer_id=args.customer,
                tug_name=args.tug,
                origin=args.origin,
                destination=args.destination,
                distance_km=args.distance_km,
                scheduled_on=args.date,
                rate_cents_per_km=args.rate_cents,
            )
        if action == "list":
            return towage.list_jobs(conn, limit=args.limit)
        if action == "show":
            return towage.get_job(conn, args.id)
        if action == "start":
            return towage.start_job(conn, actor, args.id)
        if action == "deliver":
            return towage.deliver_job(conn, actor, args.id)
        if action == "invoice":
            return towage.invoice_job(conn, actor, job_id=args.id, due_date=args.due)
        if action == "overdue":
            return towage.overdue_jobs(conn)
        if action == "report":
            return towage.towage_report(conn)

    if command == "harbour-dues":
        if action == "rate-set":
            return harbourdues.set_rate(
                conn,
                actor,
                vessel_class=args.vessel_class,
                cents_per_gt_per_day=args.cents,
            )
        if action == "rates":
            return harbourdues.list_rates(conn, limit=args.limit)
        if action == "open-charge":
            return harbourdues.open_charge(
                conn,
                actor,
                vessel_id=args.vessel,
                customer_id=args.customer,
                vessel_class=args.vessel_class,
                gross_tonnage=args.gt,
                arrived_on=args.arrived,
            )
        if action == "list":
            return harbourdues.list_charges(conn, limit=args.limit)
        if action == "show":
            return harbourdues.get_charge(conn, args.id)
        if action == "close-charge":
            return harbourdues.close_charge(conn, actor, args.id, departed_on=args.departed)
        if action == "invoice":
            return harbourdues.invoice_charge(conn, actor, charge_id=args.id, due_date=args.due)
        if action == "open-charges":
            return harbourdues.open_charges(conn)
        if action == "report":
            return harbourdues.dues_report(conn)

    if command == "salvage":
        if action == "open-case":
            return salvage.open_case(
                conn,
                actor,
                vessel_id=args.vessel,
                customer_id=args.customer,
                incident_on=args.date,
                description=args.description,
                vessel_value_cents=args.value_cents,
                award_bp=args.award_bp,
            )
        if action == "list":
            return salvage.list_cases(conn, limit=args.limit)
        if action == "show":
            return salvage.get_case(conn, args.id)
        if action == "award":
            return salvage.case_award(conn, args.id)
        if action == "settle":
            return salvage.settle_case(conn, actor, args.id, settled_cents=args.settled_cents)
        if action == "invoice":
            return salvage.invoice_case(conn, actor, case_id=args.id, due_date=args.due)
        if action == "report":
            return salvage.salvage_report(conn)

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

    if command == "upholstery":
        if action == "receive":
            return upholstery.create_job(
                conn,
                actor,
                customer_id=args.customer,
                vessel_id=args.vessel,
                item=args.item,
                fabric=args.fabric,
                received_on=args.date,
                quote_cents=args.quote_cents,
            )
        if action == "list":
            return upholstery.list_jobs(conn, limit=args.limit)
        if action == "show":
            return upholstery.get_job(conn, args.id)
        if action == "start":
            return upholstery.start_job(conn, actor, args.id)
        if action == "ready":
            return upholstery.complete_job(conn, actor, args.id, final_cents=args.final_cents)
        if action == "collect":
            return upholstery.collect_job(conn, actor, args.id)
        if action == "invoice":
            return upholstery.invoice_job(conn, actor, job_id=args.id, due_date=args.due)
        if action == "report":
            return upholstery.upholstery_report(conn, date.today())

    if command == "shuttle":
        if action == "schedule-run":
            return shuttle.schedule_run(
                conn,
                actor,
                route=args.route,
                departs_at=args.departs,
                capacity=args.capacity,
            )
        if action == "list":
            return shuttle.list_runs(conn, limit=args.limit)
        if action == "show":
            return shuttle.get_run(conn, args.id)
        if action == "book":
            return shuttle.book_seats(
                conn,
                actor,
                run_id=args.run,
                passenger_name=args.passenger,
                seats=args.seats,
            )
        if action == "bookings":
            return shuttle.list_bookings(conn, limit=args.limit)
        if action == "board":
            return shuttle.board_booking(conn, actor, args.id)
        if action == "depart":
            return shuttle.depart_run(conn, actor, args.id)
        if action == "report":
            return shuttle.shuttle_report(conn)

    if command == "bike":
        if action == "add":
            return bikehire.create_bike(
                conn,
                actor,
                code=args.code,
                kind=args.kind,
                hourly_cents=args.hourly_cents,
            )
        if action == "list":
            return bikehire.list_bikes(conn, limit=args.limit)
        if action == "show":
            return bikehire.get_bike(conn, args.id)
        if action == "hire":
            return bikehire.hire_bike(
                conn,
                actor,
                bike_id=args.bike,
                customer_id=args.customer,
                hired_at=args.at,
            )
        if action == "hires":
            return bikehire.list_hires(conn, limit=args.limit)
        if action == "return":
            return bikehire.return_bike(conn, actor, args.id, returned_at=args.at)
        if action == "status":
            return bikehire.set_bike_status(conn, actor, args.id, args.status)
        if action == "overdue":
            return bikehire.overdue_hires(conn)
        if action == "report":
            return bikehire.bikehire_report(conn)

    if command == "kayak":
        if action == "add":
            return kayaks.create_kayak(
                conn,
                actor,
                code=args.code,
                seats=args.seats,
                hourly_cents=args.hourly_cents,
            )
        if action == "list":
            return kayaks.list_kayaks(conn, limit=args.limit)
        if action == "show":
            return kayaks.get_kayak(conn, args.id)
        if action == "hire":
            return kayaks.hire_kayak(
                conn,
                actor,
                kayak_id=args.kayak,
                customer_id=args.customer,
                lifejackets=args.lifejackets,
                hired_at=args.at,
            )
        if action == "hires":
            return kayaks.list_hires(conn, limit=args.limit)
        if action == "return":
            return kayaks.return_kayak(conn, actor, args.id, returned_at=args.at)
        if action == "status":
            return kayaks.set_kayak_status(conn, actor, args.id, args.status)
        if action == "report":
            return kayaks.kayaks_report(conn)

    if command == "fishing":
        if action == "issue":
            return fishing.issue_permit(
                conn,
                actor,
                customer_id=args.customer,
                permit_type=args.type,
                starts_on=args.starts,
            )
        if action == "list":
            return fishing.list_permits(conn, limit=args.limit)
        if action == "show":
            return fishing.get_permit(conn, args.id)
        if action == "check-permit":
            return fishing.check_permit(conn, args.id, args.date or None)
        if action == "log-catch":
            return fishing.log_catch(
                conn,
                actor,
                permit_id=args.permit,
                species=args.species,
                weight_grams=args.weight_grams,
                caught_on=args.date,
                released=args.released,
            )
        if action == "catches":
            return fishing.list_catches(conn, limit=args.limit)
        if action == "revoke":
            return fishing.revoke_permit(conn, actor, args.id)
        if action == "expire":
            return fishing.expire_permits(conn, actor, args.date or None)
        if action == "report":
            return fishing.fishing_report(conn)

    if command == "paddleboard":
        if action == "add":
            return paddleboards.create_board(
                conn,
                actor,
                code=args.code,
                hourly_cents=args.hourly_cents,
            )
        if action == "list":
            return paddleboards.list_boards(conn, limit=args.limit)
        if action == "show":
            return paddleboards.get_board(conn, args.id)
        if action == "hire":
            return paddleboards.hire_board(
                conn,
                actor,
                board_id=args.board,
                customer_id=args.customer,
                hired_at=args.at,
            )
        if action == "hires":
            return paddleboards.list_hires(conn, limit=args.limit)
        if action == "return":
            return paddleboards.return_board(conn, actor, args.id, returned_at=args.at)
        if action == "status":
            return paddleboards.set_board_status(conn, actor, args.id, args.status)
        if action == "overdue":
            return paddleboards.overdue_hires(conn)
        if action == "report":
            return paddleboards.paddleboards_report(conn)

    if command == "dinghy":
        if action == "add":
            return dinghies.create_dinghy(
                conn,
                actor,
                code=args.code,
                seats=args.seats,
                daily_cents=args.daily_cents,
            )
        if action == "list":
            return dinghies.list_dinghies(conn, limit=args.limit)
        if action == "show":
            return dinghies.get_dinghy(conn, args.id)
        if action == "book":
            return dinghies.book_hire(
                conn,
                actor,
                dinghy_id=args.dinghy,
                customer_id=args.customer,
                starts_on=args.starts,
                ends_on=args.ends,
            )
        if action == "hires":
            return dinghies.list_hires(conn, limit=args.limit)
        if action == "pickup":
            return dinghies.pickup_hire(conn, actor, args.id)
        if action == "return":
            return dinghies.return_hire(conn, actor, args.id)
        if action == "cancel-hire":
            return dinghies.cancel_hire(conn, actor, args.id)
        if action == "status":
            return dinghies.set_dinghy_status(conn, actor, args.id, args.status)
        if action == "overdue":
            return dinghies.overdue_hires(conn, date.today())
        if action == "report":
            return dinghies.dinghies_report(conn, date.today())

    if command == "valeting":
        if action == "package-add":
            return valeting.create_package(
                conn,
                actor,
                code=args.code,
                name=args.name,
                price_cents=args.price_cents,
                hours_x10=args.hours_x10,
            )
        if action == "packages":
            return valeting.list_packages(conn, limit=args.limit)
        if action == "book":
            return valeting.book_job(
                conn,
                actor,
                package_id=args.package,
                vessel_id=args.vessel,
                customer_id=args.customer,
                scheduled_on=args.date,
            )
        if action == "list":
            return valeting.list_jobs(conn, limit=args.limit)
        if action == "show":
            return valeting.get_job(conn, args.id)
        if action == "complete":
            return valeting.complete_job(conn, actor, args.id)
        if action == "invoice":
            return valeting.invoice_job(conn, actor, job_id=args.id, due_date=args.due)
        if action == "overdue":
            return valeting.overdue_jobs(conn)
        if action == "report":
            return valeting.valeting_report(conn)

    raise ValidationError("unknown_command", f"unknown command: {command} {action}")
