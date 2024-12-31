"""CLI handlers for the fuel dock, yard, crew, and CSV commands."""

from __future__ import annotations

import argparse
import os
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path

from moorwise import (
    actors,
    antifouling,
    assets,
    bikehire,
    boatshow,
    brokerage,
    budgets,
    carpentry,
    carts,
    chandlery,
    charters,
    claims,
    cleaning,
    comms,
    credit_limits,
    credits,
    crew,
    csv_io,
    deposits,
    dinghies,
    diving,
    documents,
    dredging,
    drystack,
    dunning,
    electronics,
    engines,
    events,
    ferries,
    fishing,
    fuel,
    fuelprices,
    giftcards,
    harbourdues,
    incidents,
    inspections,
    jetski,
    kayaks,
    keys,
    laundry,
    lockers,
    loyalty,
    memberships,
    moorings,
    paddleboards,
    parasailing,
    parking,
    passes,
    patrols,
    pedestals,
    pilotage,
    plumbing,
    quotes,
    reconciliation,
    regattas,
    rentals,
    rigging,
    sailrepair,
    salvage,
    service_plans,
    services,
    shuttle,
    storm,
    sublets,
    surveys,
    tariffs,
    tenders,
    tides,
    tours,
    towage,
    transport,
    upholstery,
    valeting,
    visitors,
    waste,
    waterquality,
    weather,
    wifi,
    winter,
    yard,
)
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

    if command == "locker":
        if action == "add":
            return lockers.create_locker(
                conn,
                actor,
                code=args.code,
                kind=args.kind,
                size_label=args.size,
                monthly_cents=args.monthly_cents,
            )
        if action == "list":
            return lockers.list_lockers(conn)
        if action == "status":
            return lockers.set_locker_status(conn, actor, args.id, args.status)
        if action == "rent":
            return lockers.rent_locker(
                conn,
                actor,
                locker_id=args.locker_id,
                customer_id=args.customer_id,
                starts_on=args.starts,
                ends_on=args.ends,
            )
        if action == "rentals":
            return lockers.list_rentals(conn)
        if action == "end":
            return lockers.end_rental(conn, actor, args.id)
        if action == "cancel":
            return lockers.cancel_rental(conn, actor, args.id)
        if action == "invoice":
            return lockers.invoice_rental_months(
                conn,
                actor,
                rental_id=args.id,
                months=args.months,
                due_date=args.due,
            )
        if action == "report":
            return lockers.lockers_report(conn, date.today())

    if command == "service":
        if action == "book":
            return services.book_service(
                conn,
                actor,
                kind=args.kind,
                customer_id=args.customer_id,
                scheduled_at=args.at,
                vessel_id=args.vessel_id,
                units=args.units,
                unit_cents=args.unit_cents,
            )
        if action == "list":
            return services.list_services(conn)
        if action == "show":
            return services.get_service(conn, args.id)
        if action in ("done", "cancel"):
            target = "done" if action == "done" else "cancelled"
            return services.transition_service(conn, actor, args.id, target)
        if action == "invoice":
            return services.invoice_service(conn, actor, service_id=args.id, due_date=args.due)
        if action == "report":
            return services.services_report(conn)

    if command == "mooring":
        if action == "add":
            return moorings.create_mooring(
                conn,
                actor,
                code=args.code,
                max_length_cm=args.max_length_cm,
                max_weight_kg=args.max_weight_kg,
                nightly_cents=args.nightly_cents,
                last_inspected_on=args.inspected,
            )
        if action == "list":
            return moorings.list_moorings(conn)
        if action == "inspect":
            return moorings.record_inspection(conn, actor, args.id, args.date)
        if action == "status":
            return moorings.set_mooring_status(conn, actor, args.id, args.status)
        if action == "book":
            return moorings.book_mooring(
                conn,
                actor,
                mooring_id=args.mooring_id,
                vessel_id=args.vessel_id,
                vessel_weight_kg=args.weight_kg,
                starts_on=args.starts,
                ends_on=args.ends,
            )
        if action == "stays":
            return moorings.list_stays(conn)
        if action in ("occupy", "complete", "cancel"):
            targets = {
                "occupy": "occupied",
                "complete": "completed",
                "cancel": "cancelled",
            }
            return moorings.transition_stay(conn, actor, args.id, targets[action])
        if action == "report":
            return moorings.moorings_report(conn, date.today())

    if command == "credit":
        if action == "issue":
            return credits.issue_credit(
                conn,
                actor,
                customer_id=args.customer_id,
                amount_cents=args.amount_cents,
                reason=args.reason,
                invoice_id=args.invoice_id,
            )
        if action == "list":
            return credits.list_credits(conn)
        if action == "show":
            return credits.get_credit(conn, args.id)
        if action == "void":
            return credits.void_credit(conn, actor, args.id)
        if action == "apply":
            return credits.apply_credit(conn, actor, credit_id=args.id, invoice_id=args.invoice_id)
        if action == "allocate":
            return credits.allocate_payment(
                conn,
                actor,
                customer_id=args.customer_id,
                amount_cents=args.amount_cents,
                method=args.method,
                received_date=args.date,
            )
        if action == "report":
            return credits.credits_report(conn)

    if command == "winter":
        if action == "space-add":
            return winter.create_space(
                conn,
                actor,
                code=args.code,
                max_length_cm=args.max_length_cm,
                max_beam_cm=args.max_beam_cm,
                monthly_cents=args.monthly_cents,
                indoor=args.indoor,
            )
        if action == "space-list":
            return winter.list_spaces(conn)
        if action == "space-status":
            return winter.set_space_status(conn, actor, args.id, args.status)
        if action == "book":
            return winter.book_winter(
                conn,
                actor,
                space_id=args.space_id,
                vessel_id=args.vessel_id,
                starts_on=args.starts,
                ends_on=args.ends,
            )
        if action == "bookings":
            return winter.list_bookings(conn)
        if action in ("store", "launch", "cancel"):
            targets = {
                "store": "stored",
                "launch": "launched",
                "cancel": "cancelled",
            }
            return winter.transition_booking(conn, actor, args.id, targets[action])
        if action == "invoice":
            return winter.invoice_booking_months(
                conn,
                actor,
                booking_id=args.id,
                months=args.months,
                due_date=args.due,
            )
        if action == "report":
            return winter.winter_report(conn, date.today())

    if command == "regatta":
        if action == "create":
            return regattas.create_regatta(
                conn,
                actor,
                name=args.name,
                race_date=args.date,
                entry_fee_cents=args.entry_fee_cents,
                max_entries=args.max_entries,
            )
        if action == "list":
            return regattas.list_regattas(conn)
        if action in ("close", "finish", "cancel"):
            targets = {
                "close": "closed",
                "finish": "finished",
                "cancel": "cancelled",
            }
            return regattas.transition_regatta(conn, actor, args.id, targets[action])
        if action == "enter":
            return regattas.enter_regatta(
                conn,
                actor,
                regatta_id=args.regatta_id,
                vessel_id=args.vessel_id,
                sail_number=args.sail_number,
            )
        if action == "entries":
            return regattas.list_entries(conn, regatta_id=args.regatta_id)
        if action == "withdraw":
            return regattas.withdraw_entry(conn, actor, args.id)
        if action == "result":
            return regattas.record_result(conn, actor, args.id, args.seconds)
        if action == "dnf":
            return regattas.mark_dnf(conn, actor, args.id)
        if action == "invoice":
            return regattas.invoice_entry_fee(conn, actor, entry_id=args.id, due_date=args.due)
        if action == "results":
            return regattas.regatta_results(conn, args.regatta_id)
        if action == "report":
            return regattas.regattas_report(conn)

    if command == "deposit":
        if action == "hold":
            return deposits.hold_deposit(
                conn,
                actor,
                customer_id=args.customer_id,
                source=args.source,
                source_id=args.source_id,
                amount_cents=args.amount_cents,
            )
        if action == "list":
            return deposits.list_deposits(conn)
        if action == "show":
            return deposits.get_deposit(conn, args.id)
        if action == "return":
            return deposits.return_deposit(conn, actor, args.id, args.amount_cents)
        if action == "forfeit":
            return deposits.forfeit_deposit(conn, actor, args.id, args.amount_cents, args.reason)
        if action == "apply":
            return deposits.apply_deposit_to_invoice(
                conn,
                actor,
                deposit_id=args.id,
                invoice_id=args.invoice_id,
                amount_cents=args.amount_cents,
            )
        if action == "report":
            return deposits.deposits_report(conn)

    if command == "dunning":
        if action == "candidates":
            return dunning.dunning_candidates(conn, date.today())
        if action == "run":
            return dunning.run_dunning(conn, actor, date.today())
        if action == "list":
            return dunning.list_notices(conn)
        if action == "report":
            return dunning.dunning_report(conn)

    if command == "stack":
        if action == "slot-add":
            return drystack.create_slot(
                conn,
                actor,
                code=args.code,
                level=args.level,
                max_length_cm=args.max_length_cm,
                max_weight_kg=args.max_weight_kg,
                monthly_cents=args.monthly_cents,
            )
        if action == "slot-list":
            return drystack.list_slots(conn)
        if action == "slot-status":
            return drystack.set_slot_status(conn, actor, args.id, args.status)
        if action == "book":
            return drystack.book_stack(
                conn,
                actor,
                slot_id=args.slot_id,
                vessel_id=args.vessel_id,
                vessel_weight_kg=args.weight_kg,
                starts_on=args.starts,
                ends_on=args.ends,
            )
        if action == "bookings":
            return drystack.list_bookings(conn)
        if action in ("store", "launch", "cancel"):
            targets = {"store": "stored", "launch": "launched", "cancel": "cancelled"}
            return drystack.transition_booking(conn, actor, args.id, targets[action])
        if action == "invoice":
            return drystack.invoice_booking_months(
                conn,
                actor,
                booking_id=args.id,
                months=args.months,
                due_date=args.due,
            )
        if action == "move":
            return drystack.record_move(
                conn,
                actor,
                booking_id=args.booking_id,
                moved_at=args.at,
                direction=args.direction,
            )
        if action == "moves":
            return drystack.list_moves(conn)
        if action == "report":
            return drystack.drystack_report(conn, date.today())

    if command == "document":
        if action == "add":
            return documents.add_document(
                conn,
                actor,
                owner_kind=args.owner_kind,
                owner_id=args.owner_id,
                doc_kind=args.kind,
                reference=args.reference,
                issued_on=args.issued,
                expires_on=args.expires,
            )
        if action == "list":
            return documents.list_documents(conn)
        if action == "show":
            return documents.get_document(conn, args.id)
        if action == "void":
            return documents.void_document(conn, actor, args.id)
        if action == "expiring":
            return documents.expiring_documents(conn, date.today())
        if action == "expired":
            return documents.expired_documents(conn, date.today())
        if action == "compliance":
            return documents.vessel_compliance(conn, args.vessel_id, date.today())
        if action == "report":
            return documents.documents_report(conn, date.today())

    if command == "credit-limit":
        if action == "set":
            return credit_limits.set_credit_limit(
                conn,
                actor,
                customer_id=args.customer_id,
                limit_cents=args.limit_cents,
            )
        if action == "show":
            return credit_limits.get_credit_limit(conn, args.customer_id)
        if action == "hold":
            return credit_limits.place_hold(
                conn, actor, customer_id=args.customer_id, reason=args.reason
            )
        if action == "release":
            return credit_limits.release_hold(conn, actor, customer_id=args.customer_id)
        if action == "check":
            return credit_limits.check_credit(conn, args.customer_id, args.additional_cents)
        if action == "report":
            return credit_limits.credit_report(conn)

    if command == "pedestal":
        if action == "add":
            return pedestals.create_pedestal(
                conn,
                actor,
                code=args.code,
                amps=args.amps,
                berth_id=args.berth_id,
            )
        if action == "list":
            return pedestals.list_pedestals(conn)
        if action == "status":
            return pedestals.set_pedestal_status(conn, actor, args.id, args.status)
        if action == "assign":
            return pedestals.assign_pedestal(
                conn,
                actor,
                pedestal_id=args.pedestal_id,
                vessel_id=args.vessel_id,
                vessel_amps=args.vessel_amps,
                starts_on=args.starts,
                ends_on=args.ends,
                daily_cents=args.daily_cents,
            )
        if action == "assignments":
            return pedestals.list_assignments(conn)
        if action == "end":
            return pedestals.end_assignment(conn, actor, args.id)
        if action == "cancel":
            return pedestals.cancel_assignment(conn, actor, args.id)
        if action == "invoice":
            return pedestals.invoice_assignment(
                conn, actor, assignment_id=args.id, due_date=args.due
            )
        if action == "report":
            return pedestals.pedestals_report(conn, date.today())

    if command == "brokerage":
        if action == "list-vessel":
            return brokerage.create_listing(
                conn,
                actor,
                vessel_id=args.vessel_id,
                asking_cents=args.asking_cents,
                commission_bp=args.commission_basis_points,
            )
        if action == "listings":
            return brokerage.list_listings(conn)
        if action == "show":
            return brokerage.get_listing(conn, args.id)
        if action == "withdraw":
            return brokerage.withdraw_listing(conn, actor, args.id)
        if action == "offer":
            return brokerage.make_offer(
                conn,
                actor,
                listing_id=args.listing_id,
                buyer_customer_id=args.buyer_id,
                amount_cents=args.amount_cents,
            )
        if action == "offers":
            return brokerage.list_offers(conn)
        if action == "accept":
            return brokerage.accept_offer(conn, actor, args.id)
        if action == "reject":
            return brokerage.reject_offer(conn, actor, args.id)
        if action == "withdraw-offer":
            return brokerage.withdraw_offer(conn, actor, args.id)
        if action == "sell":
            return brokerage.complete_sale(
                conn,
                actor,
                listing_id=args.id,
                sale_cents=args.sale_cents,
                due_date=args.due,
            )
        if action == "report":
            return brokerage.brokerage_report(conn)

    if command == "plan":
        if action == "create":
            return service_plans.create_plan(
                conn,
                actor,
                vessel_id=args.vessel_id,
                name=args.name,
                interval_days=args.interval_days,
                price_cents=args.price_cents,
                starts_on=args.starts,
            )
        if action == "list":
            return service_plans.list_plans(conn)
        if action == "pause":
            return service_plans.pause_plan(conn, actor, args.id)
        if action == "resume":
            return service_plans.resume_plan(conn, actor, args.id)
        if action == "cancel":
            return service_plans.cancel_plan(conn, actor, args.id)
        if action == "generate":
            return service_plans.generate_visits(conn, actor, args.horizon)
        if action == "visits":
            return service_plans.list_visits(conn)
        if action == "due":
            return service_plans.due_visits(conn, date.today())
        if action == "complete":
            return service_plans.complete_visit(conn, actor, args.id, args.date)
        if action == "skip":
            return service_plans.skip_visit(conn, actor, args.id)
        if action == "invoice":
            return service_plans.invoice_visit(conn, actor, visit_id=args.id, due_date=args.due)
        if action == "report":
            return service_plans.service_plans_report(conn, date.today())

    if command == "waste":
        if action == "container-add":
            return waste.create_container(
                conn,
                actor,
                code=args.code,
                waste_kind=args.kind,
                capacity_litres=args.capacity_litres,
            )
        if action == "containers":
            return waste.list_containers(conn)
        if action == "status":
            return waste.waste_status(conn)
        if action == "deposit":
            return waste.record_deposit(
                conn,
                actor,
                container_id=args.container_id,
                litres=args.litres,
                deposited_on=args.date,
                vessel_id=args.vessel_id,
            )
        if action == "deposits":
            return waste.list_deposits(conn)
        if action == "collect":
            return waste.record_collection(
                conn,
                actor,
                container_id=args.container_id,
                litres=args.litres,
                collector=args.collector,
                collected_on=args.date,
                manifest_ref=args.manifest,
            )
        if action == "collections":
            return waste.list_collections(conn)
        if action == "remove":
            return waste.remove_container(conn, actor, args.id)
        if action == "report":
            return waste.waste_report(conn)

    if command == "key":
        if action == "add":
            return keys.create_key(conn, actor, code=args.code, kind=args.kind)
        if action == "list":
            return keys.list_keys(conn)
        if action == "issue":
            return keys.issue_key(
                conn,
                actor,
                key_id=args.key_id,
                customer_id=args.customer_id,
                issued_on=args.issued,
                due_on=args.due,
                deposit_cents=args.deposit_cents,
            )
        if action == "issues":
            return keys.list_issues(conn)
        if action == "return":
            return keys.return_key(conn, actor, args.id)
        if action == "lost":
            return keys.mark_lost(conn, actor, args.id)
        if action == "retire":
            return keys.retire_key(conn, actor, args.id)
        if action == "overdue":
            return keys.overdue_issues(conn, date.today())
        if action == "report":
            return keys.keys_report(conn, date.today())

    if command == "charter":
        if action == "boat-add":
            return charters.create_boat(
                conn,
                actor,
                vessel_id=args.vessel_id,
                hourly_cents=args.hourly_cents,
                max_guests=args.max_guests,
                captain_required=args.captain_required,
            )
        if action == "boats":
            return charters.list_boats(conn)
        if action == "boat-status":
            return charters.set_boat_status(conn, actor, args.id, args.status)
        if action == "book":
            return charters.book_charter(
                conn,
                actor,
                boat_id=args.boat_id,
                customer_id=args.customer_id,
                starts_at=args.starts,
                ends_at=args.ends,
                guests=args.guests,
                captain_name=args.captain,
            )
        if action == "bookings":
            return charters.list_bookings(conn)
        if action in ("complete", "cancel"):
            target = "completed" if action == "complete" else "cancelled"
            return charters.transition_booking(conn, actor, args.id, target)
        if action == "invoice":
            return charters.invoice_booking(conn, actor, booking_id=args.id, due_date=args.due)
        if action == "report":
            return charters.charters_report(conn)

    if command == "sublet":
        if action == "request":
            return sublets.request_sublet(
                conn,
                actor,
                contract_id=args.contract_id,
                subtenant_customer_id=args.subtenant_id,
                vessel_id=args.vessel_id,
                starts_on=args.starts,
                ends_on=args.ends,
                monthly_cents=args.monthly_cents,
                marina_fee_basis_points=args.marina_fee_basis_points,
            )
        if action == "list":
            return sublets.list_sublets(conn)
        if action == "show":
            return sublets.get_sublet(conn, args.id)
        if action == "approve":
            return sublets.approve_sublet(conn, actor, args.id)
        if action == "reject":
            return sublets.reject_sublet(conn, actor, args.id)
        if action == "activate":
            return sublets.activate_sublet(conn, actor, args.id)
        if action == "end":
            return sublets.end_sublet(conn, actor, args.id)
        if action == "cancel":
            return sublets.cancel_sublet(conn, actor, args.id)
        if action == "invoice":
            return sublets.invoice_sublet_months(
                conn,
                actor,
                sublet_id=args.id,
                months=args.months,
                due_date=args.due,
            )
        if action == "report":
            return sublets.sublets_report(conn)

    if command == "storm":
        if action == "event":
            return storm.create_event(
                conn,
                actor,
                name=args.name,
                forecast_landfall=args.landfall,
                category=args.category,
            )
        if action == "events":
            return storm.list_events(conn)
        if action in ("warning", "passed", "cancel"):
            target = "cancelled" if action == "cancel" else action
            return storm.transition_event(conn, actor, args.id, target)
        if action == "generate":
            return storm.generate_actions(conn, actor, args.event_id)
        if action == "actions":
            return storm.list_actions(conn)
        if action == "done":
            return storm.complete_action(conn, actor, args.id)
        if action == "skip":
            return storm.skip_action(conn, actor, args.id)
        if action == "readiness":
            return storm.storm_readiness(conn, args.event_id)
        if action == "report":
            return storm.storm_report(conn)

    if command == "membership":
        if action == "tier-add":
            return memberships.create_tier(
                conn,
                actor,
                code=args.code,
                name=args.name,
                annual_cents=args.annual_cents,
                discount_bp=args.discount_basis_points,
                guest_passes_per_year=args.guest_passes,
            )
        if action == "tiers":
            return memberships.list_tiers(conn)
        if action == "join":
            return memberships.join_membership(
                conn,
                actor,
                customer_id=args.customer_id,
                tier_id=args.tier_id,
                starts_on=args.starts,
            )
        if action == "list":
            return memberships.list_memberships(conn)
        if action == "renew":
            return memberships.renew_membership(conn, actor, args.id)
        if action == "cancel":
            return memberships.cancel_membership(conn, actor, args.id)
        if action == "guest-pass":
            return memberships.use_guest_pass(conn, actor, args.id)
        if action == "expire":
            return memberships.expire_memberships(conn, actor, date.today())
        if action == "discount":
            return {
                "customer_id": args.customer_id,
                "amount_cents": args.amount_cents,
                "discount_cents": memberships.member_discount(
                    conn, args.customer_id, args.amount_cents, date.today()
                ),
            }
        if action == "report":
            return memberships.memberships_report(conn)

    if command == "bank":
        if action == "add-line":
            return reconciliation.import_bank_lines(
                conn,
                actor,
                [
                    {
                        "statement_date": args.date,
                        "description": args.description,
                        "amount_cents": args.amount_cents,
                        "reference": args.reference,
                    }
                ],
            )
        if action == "lines":
            return reconciliation.list_bank_lines(conn)
        if action == "auto-match":
            return reconciliation.auto_match(conn, actor)
        if action == "match":
            return reconciliation.manual_match(conn, actor, args.id, args.payment_id)
        if action == "ignore":
            return reconciliation.ignore_line(conn, actor, args.id)
        if action == "report":
            return reconciliation.reconciliation_report(conn)

    if command == "incident":
        if action == "report-new":
            return incidents.report_incident(
                conn,
                actor,
                kind=args.kind,
                severity=args.severity,
                title=args.title,
                berth_id=args.berth_id,
                vessel_id=args.vessel_id,
            )
        if action == "list":
            return incidents.list_incidents(conn)
        if action == "show":
            return incidents.get_incident(conn, args.id)
        if action == "note":
            return incidents.add_note(conn, actor, args.id, args.text)
        if action == "investigate":
            return incidents.transition_incident(conn, actor, args.id, "investigating")
        if action == "resolve":
            return incidents.transition_incident(
                conn,
                actor,
                args.id,
                "resolved",
                resolution=args.resolution,
            )
        if action == "close":
            return incidents.transition_incident(conn, actor, args.id, "closed")
        if action == "open":
            return incidents.open_incidents_by_severity(conn)
        if action == "overdue":
            now = datetime.now(timezone.utc).replace(tzinfo=None)
            return incidents.overdue_critical(conn, now)
        if action == "report":
            return incidents.incidents_report(conn)

    if command == "tender":
        if action == "spot-add":
            return tenders.create_spot(
                conn,
                actor,
                code=args.code,
                max_length_cm=args.max_length_cm,
                monthly_cents=args.monthly_cents,
            )
        if action == "spots":
            return tenders.list_spots(conn)
        if action == "spot-status":
            return tenders.set_spot_status(conn, actor, args.id, args.status)
        if action == "assign":
            return tenders.assign_tender(
                conn,
                actor,
                spot_id=args.spot_id,
                customer_id=args.customer_id,
                tender_name=args.name,
                length_cm=args.length_cm,
                starts_on=args.starts,
                ends_on=args.ends,
            )
        if action == "assignments":
            return tenders.list_assignments(conn)
        if action == "end":
            return tenders.end_assignment(conn, actor, args.id)
        if action == "cancel":
            return tenders.cancel_assignment(conn, actor, args.id)
        if action == "invoice":
            return tenders.invoice_assignment_months(
                conn,
                actor,
                assignment_id=args.id,
                months=args.months,
                due_date=args.due,
            )
        if action == "report":
            return tenders.tenders_report(conn, date.today())

    if command == "visitor":
        if action == "register":
            return visitors.register_visitor(
                conn,
                actor,
                vessel_name=args.vessel_name,
                registration=args.registration,
                owner_name=args.owner_name,
                length_cm=args.length_cm,
                beam_cm=args.beam_cm,
                draft_cm=args.draft_cm,
                arrived_on=args.arrived,
                nightly_cents=args.nightly_cents,
            )
        if action == "list":
            return visitors.list_visitors(conn)
        if action == "show":
            return visitors.get_visitor(conn, args.id)
        if action == "assign":
            return visitors.assign_berth(
                conn, actor, args.id, args.berth_id, departs_on=args.departs
            )
        if action == "arrive":
            return visitors.arrive(conn, actor, args.id)
        if action == "depart":
            return visitors.depart(conn, actor, args.id, args.date)
        if action == "cancel":
            return visitors.cancel_visitor(conn, actor, args.id)
        if action == "invoice":
            return visitors.invoice_visitor(
                conn,
                actor,
                args.id,
                customer_id=args.customer_id,
                due_date=args.due,
            )
        if action == "report":
            return visitors.visitors_report(conn)

    if command == "actor":
        if action == "register":
            return actors.register_actor(conn, actor, name=args.name, role=args.role)
        if action == "list":
            return actors.list_actors(conn)
        if action == "show":
            return actors.get_actor(conn, args.name)
        if action == "role":
            return actors.set_actor_role(conn, actor, args.name, args.role)
        if action == "deactivate":
            return actors.deactivate_actor(conn, actor, args.name)
        if action == "reactivate":
            return actors.reactivate_actor(conn, actor, args.name)
        if action == "strict":
            return actors.set_strict_mode(conn, actor, args.state == "on")
        if action == "report":
            return actors.actors_report(conn)

    if command == "survey":
        if action == "add":
            return surveys.create_survey(
                conn,
                actor,
                vessel_id=args.vessel_id,
                surveyor=args.surveyor,
                surveyed_on=args.date,
                overall_rating=args.rating,
            )
        if action == "list":
            return surveys.list_surveys(conn)
        if action == "show":
            return surveys.get_survey(conn, args.id)
        if action == "finding":
            return surveys.add_finding(
                conn,
                actor,
                args.id,
                area=args.area,
                severity=args.severity,
                note=args.note,
                estimated_cents=args.estimated_cents,
            )
        if action == "finalize":
            return surveys.finalize_survey(conn, actor, args.id)
        if action == "summary":
            return surveys.survey_summary(conn, args.id)
        if action == "latest":
            result = surveys.latest_survey(conn, args.vessel_id)
            return result if result is not None else {"latest": None}
        if action == "report":
            return surveys.surveys_report(conn)

    if command == "parking":
        if action == "zone-add":
            return parking.create_zone(
                conn,
                actor,
                code=args.code,
                capacity=args.capacity,
                daily_cents=args.daily_cents,
            )
        if action == "zones":
            return parking.list_zones(conn)
        if action == "zone-status":
            return parking.set_zone_status(conn, actor, args.id, args.status)
        if action == "issue":
            return parking.issue_permit(
                conn,
                actor,
                zone_id=args.zone_id,
                customer_id=args.customer_id,
                plate=args.plate,
                starts_on=args.starts,
                ends_on=args.ends,
            )
        if action == "permits":
            return parking.list_permits(conn)
        if action == "show":
            return parking.get_permit(conn, args.id)
        if action == "end":
            return parking.end_permit(conn, actor, args.id)
        if action == "cancel":
            return parking.cancel_permit(conn, actor, args.id)
        if action == "invoice":
            return parking.invoice_permit(conn, actor, permit_id=args.id, due_date=args.due)
        if action == "occupancy":
            return parking.zone_occupancy(conn, args.zone_id, date.fromisoformat(args.date))
        if action == "report":
            return parking.parking_report(conn, date.today())

    if command == "claim":
        if action == "file":
            return claims.file_claim(
                conn,
                actor,
                vessel_id=args.vessel_id,
                policy_number=args.policy,
                incident_on=args.incident_on,
                description=args.description,
                claimed_cents=args.claimed_cents,
                deductible_cents=args.deductible_cents,
                filed_on=args.filed_on,
            )
        if action == "list":
            return claims.list_claims(conn)
        if action == "show":
            return claims.get_claim(conn, args.id)
        if action == "review":
            return claims.start_review(conn, actor, args.id)
        if action == "approve":
            return claims.approve_claim(conn, actor, args.id, args.approved_cents)
        if action == "deny":
            return claims.deny_claim(conn, actor, args.id, args.reason)
        if action == "pay":
            return claims.record_claim_payment(
                conn,
                actor,
                claim_id=args.id,
                amount_cents=args.amount_cents,
                paid_on=args.paid_on,
            )
        if action == "payments":
            return claims.list_claim_payments(conn, args.id)
        if action == "close":
            return claims.close_claim(conn, actor, args.id)
        if action == "report":
            return claims.claims_report(conn)

    if command == "comm":
        if action == "log":
            return comms.log_comm(
                conn,
                actor,
                customer_id=args.customer_id,
                channel=args.channel,
                direction=args.direction,
                subject=args.subject,
                follow_up_on=args.follow_up,
            )
        if action == "list":
            return comms.list_comms(conn)
        if action == "show":
            return comms.get_comm(conn, args.id)
        if action == "done":
            return comms.mark_done(conn, actor, args.id)
        if action == "due":
            return comms.due_follow_ups(conn, date.today())
        if action == "preference":
            return comms.get_preference(conn, args.customer_id)
        if action == "set-preference":
            return comms.set_preference(
                conn,
                actor,
                args.customer_id,
                preferred_channel=args.channel,
                marketing_opt_in=args.marketing_opt_in,
            )
        if action == "report":
            return comms.comms_report(conn)

    if command == "quote":
        if action == "create":
            return quotes.create_quote(
                conn,
                actor,
                berth_id=args.berth_id,
                vessel_length_cm=args.vessel_length_cm,
                starts_on=args.starts,
                ends_on=args.ends,
                customer_id=args.customer_id or None,
            )
        if action == "list":
            return quotes.list_quotes(conn)
        if action == "show":
            return quotes.get_quote(conn, args.id)
        if action == "accept":
            return quotes.accept_quote(conn, actor, args.id)
        if action == "expire":
            return quotes.expire_quotes(conn, actor)
        if action == "convert":
            return quotes.convert_quote(conn, actor, args.id, vessel_id=args.vessel_id)
        if action == "report":
            return quotes.quotes_report(conn)

    if command == "inspection":
        if action == "schedule":
            return inspections.schedule_inspection(
                conn,
                actor,
                area=args.area,
                inspector=args.inspector,
                inspected_on=args.date,
                interval_days=args.interval_days,
            )
        if action == "list":
            return inspections.list_inspections(conn)
        if action == "show":
            return inspections.get_inspection(conn, args.id)
        if action == "item":
            return inspections.record_item(
                conn,
                actor,
                args.id,
                item=args.name,
                result=args.result,
                corrective_action=args.corrective_action,
                due_on=args.due,
            )
        if action == "complete":
            return inspections.complete_inspection(conn, actor, args.id)
        if action == "resolve-item":
            return inspections.resolve_item(conn, actor, args.id)
        if action == "overdue":
            return inspections.overdue_corrective_actions(conn, date.today())
        if action == "due":
            return inspections.due_inspections(conn, date.today())
        if action == "report":
            return inspections.inspections_report(conn, date.today())

    if command == "giftcard":
        if action == "issue":
            return giftcards.issue_gift_card(
                conn,
                actor,
                amount_cents=args.amount_cents,
                expires_on=args.expires,
                code=args.code,
                purchased_by_customer_id=args.customer_id,
            )
        if action == "list":
            return giftcards.list_gift_cards(conn)
        if action == "show":
            return giftcards.get_gift_card(conn, args.id)
        if action == "redeem":
            return giftcards.redeem_gift_card(
                conn,
                actor,
                card_id=args.id,
                invoice_id=args.invoice_id,
                amount_cents=args.amount_cents,
            )
        if action == "cancel":
            return giftcards.cancel_gift_card(conn, actor, args.id)
        if action == "expire":
            return giftcards.expire_gift_cards(conn, actor)
        if action == "redemptions":
            return giftcards.list_redemptions(conn, args.id)
        if action == "report":
            return giftcards.gift_cards_report(conn)

    if command == "loyalty":
        if action == "earn":
            return loyalty.earn_points(
                conn,
                actor,
                customer_id=args.customer_id,
                invoice_id=args.invoice_id,
            )
        if action == "redeem":
            return loyalty.redeem_points(
                conn, actor, customer_id=args.customer_id, points=args.points
            )
        if action == "adjust":
            return loyalty.adjust_points(
                conn,
                actor,
                customer_id=args.customer_id,
                points=args.points,
                reference=args.reference,
            )
        if action == "account":
            return loyalty.get_account(conn, args.customer_id)
        if action == "accounts":
            return loyalty.list_accounts(conn)
        if action == "events":
            return loyalty.list_events(conn)
        if action == "report":
            return loyalty.loyalty_report(conn)

    if command == "weather":
        if action == "record":
            return weather.record_reading(
                conn,
                actor,
                observed_at=args.observed,
                wind_knots=args.wind_knots,
                gust_knots=args.gust_knots,
                direction_deg=args.direction_deg,
                pressure_hpa_x10=args.pressure_x10,
                temperature_c_x10=args.temperature_x10,
                visibility_m=args.visibility_m,
            )
        if action == "list":
            return weather.list_readings(conn)
        if action == "daily":
            return weather.daily_summary(conn, date.fromisoformat(args.date))
        if action == "gale-days":
            return weather.gale_days(conn, args.month)
        if action == "report":
            return weather.weather_report(conn)

    if command == "rental":
        if action == "equipment-add":
            return rentals.create_equipment(
                conn,
                actor,
                code=args.code,
                name=args.name,
                kind=args.kind,
                daily_cents=args.daily_cents,
                deposit_cents=args.deposit_cents,
            )
        if action == "equipment":
            return rentals.list_equipment(conn)
        if action == "equipment-status":
            return rentals.set_equipment_status(conn, actor, args.id, args.status)
        if action == "book":
            return rentals.book_rental(
                conn,
                actor,
                equipment_id=args.equipment_id,
                customer_id=args.customer_id,
                starts_on=args.starts,
                ends_on=args.ends,
            )
        if action == "list":
            return rentals.list_rentals(conn)
        if action == "show":
            return rentals.get_rental(conn, args.id)
        if action == "checkout":
            return rentals.checkout_rental(conn, actor, args.id)
        if action == "return":
            return rentals.return_rental(conn, actor, args.id)
        if action == "cancel":
            return rentals.cancel_rental(conn, actor, args.id)
        if action == "invoice":
            return rentals.invoice_rental(conn, actor, rental_id=args.id, due_date=args.due)
        if action == "overdue":
            return rentals.overdue_rentals(conn, date.today())
        if action == "report":
            return rentals.rentals_report(conn, date.today())

    if command == "cleaning":
        if action == "plan-add":
            return cleaning.create_plan(
                conn,
                actor,
                vessel_id=args.vessel_id,
                frequency_days=args.frequency_days,
                price_cents=args.price_cents,
                starts_on=args.starts,
            )
        if action == "plans":
            return cleaning.list_plans(conn)
        if action == "generate":
            return cleaning.generate_jobs(conn, actor, args.horizon)
        if action == "jobs":
            return cleaning.list_jobs(conn)
        if action == "show":
            return cleaning.get_job(conn, args.id)
        if action == "complete":
            return cleaning.complete_job(conn, actor, args.id)
        if action == "skip":
            return cleaning.skip_job(conn, actor, args.id)
        if action == "cancel":
            return cleaning.cancel_job(conn, actor, args.id)
        if action == "invoice":
            return cleaning.invoice_job(conn, actor, job_id=args.id, due_date=args.due)
        if action == "overdue":
            return cleaning.overdue_jobs(conn, date.today())
        if action == "report":
            return cleaning.cleaning_report(conn, date.today())

    if command == "patrol":
        if action == "route-add":
            return patrols.create_route(
                conn,
                actor,
                code=args.code,
                name=args.name,
                checkpoints_count=args.checkpoints,
            )
        if action == "routes":
            return patrols.list_routes(conn)
        if action == "start":
            return patrols.start_patrol(
                conn,
                actor,
                route_id=args.route_id,
                staff_id=args.staff_id,
                started_at=args.started,
            )
        if action == "list":
            return patrols.list_patrols(conn)
        if action == "show":
            return patrols.get_patrol(conn, args.id)
        if action == "checkpoint":
            return patrols.check_checkpoint(
                conn,
                actor,
                args.id,
                checkpoint=args.checkpoint,
                checked_at=args.checked,
            )
        if action == "checks":
            return patrols.list_checks(conn, args.id)
        if action == "complete":
            return patrols.complete_patrol(conn, actor, args.id, ended_at=args.ended)
        if action == "abandon":
            return patrols.abandon_patrol(conn, actor, args.id)
        if action == "report":
            return patrols.patrols_report(conn)

    if command == "shop":
        if action == "product-add":
            return chandlery.create_product(
                conn,
                actor,
                sku=args.sku,
                name=args.name,
                price_cents=args.price_cents,
                stock=args.stock,
                reorder_level=args.reorder_level,
            )
        if action == "products":
            return chandlery.list_products(conn)
        if action == "restock":
            return chandlery.restock(conn, actor, args.id, args.quantity)
        if action == "low-stock":
            return chandlery.low_stock(conn)
        if action == "sell":
            lines = []
            for raw in args.line:
                product, _, quantity = raw.partition(":")
                lines.append((int(product), int(quantity)))
            return chandlery.sell(conn, actor, lines=lines, customer_id=args.customer_id)
        if action == "sales":
            return chandlery.list_sales(conn)
        if action == "show":
            return chandlery.get_sale(conn, args.id)
        if action == "refund":
            return chandlery.refund_sale(conn, actor, args.id)
        if action == "report":
            return chandlery.sales_report(conn)

    if command == "laundry":
        if action == "machine-add":
            return laundry.create_machine(
                conn,
                actor,
                code=args.code,
                kind=args.kind,
                price_cents=args.price_cents,
                cycle_minutes=args.cycle_minutes,
            )
        if action == "machines":
            return laundry.list_machines(conn)
        if action == "machine-status":
            return laundry.set_machine_status(conn, actor, args.id, args.status)
        if action == "start":
            return laundry.start_cycle(
                conn,
                actor,
                machine_id=args.machine_id,
                customer_id=args.customer_id,
                started_at=args.started,
            )
        if action == "cycles":
            return laundry.list_cycles(conn)
        if action == "show":
            return laundry.get_cycle(conn, args.id)
        if action == "complete":
            return laundry.complete_cycle(conn, actor, args.id)
        if action == "cancel":
            return laundry.cancel_cycle(conn, actor, args.id)
        if action == "complete-due":
            return laundry.complete_due_cycles(conn, actor)
        if action == "invoice":
            return laundry.invoice_cycles(
                conn, actor, customer_id=args.customer_id, due_date=args.due
            )
        if action == "report":
            return laundry.laundry_report(conn)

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
            return fuelprices.list_prices(conn)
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
            return tides.list_events(conn)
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
            return budgets.list_budgets(conn)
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
            return budgets.list_expenses(conn)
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
            return assets.list_assets(conn)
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
            return dredging.list_projects(conn)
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
            return dredging.list_logs(conn)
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
            return waterquality.list_samples(conn)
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
            return carts.list_carts(conn)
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
            return carts.list_checkouts(conn)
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
            return ferries.list_routes(conn)
        if action == "schedule-trip":
            return ferries.schedule_trip(
                conn,
                actor,
                route_id=args.route,
                departs_at=args.departs,
            )
        if action == "trips":
            return ferries.list_trips(conn)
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
            return ferries.list_tickets(conn)
        if action == "board":
            return ferries.board_ticket(conn, actor, args.id)
        if action == "depart":
            return ferries.depart_trip(conn, actor, args.id)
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
            return diving.list_jobs(conn)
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
            return sailrepair.list_jobs(conn)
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
            return transport.list_jobs(conn)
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
            return wifi.list_plans(conn)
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
            return wifi.list_vouchers(conn)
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
            return engines.list_jobs(conn)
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
            return rigging.list_jobs(conn)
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
            return rigging.list_items(conn, job_id=args.id)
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
            return electronics.list_jobs(conn)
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
            return valeting.list_packages(conn)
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
            return valeting.list_jobs(conn)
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
            return pilotage.list_jobs(conn)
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
            return towage.list_jobs(conn)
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
            return harbourdues.list_rates(conn)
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
            return harbourdues.list_charges(conn)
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
            return salvage.list_cases(conn)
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
            return module.list_jobs(conn)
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
            return upholstery.list_jobs(conn)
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
            return shuttle.list_runs(conn)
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
            return shuttle.list_bookings(conn)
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
            return bikehire.list_bikes(conn)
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
            return bikehire.list_hires(conn)
        if action == "return":
            return bikehire.return_bike(conn, actor, args.id, returned_at=args.at)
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
            return kayaks.list_kayaks(conn)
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
            return kayaks.list_hires(conn)
        if action == "return":
            return kayaks.return_kayak(conn, actor, args.id, returned_at=args.at)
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
            return fishing.list_permits(conn)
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
            return fishing.list_catches(conn)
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
            return paddleboards.list_boards(conn)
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
            return paddleboards.list_hires(conn)
        if action == "return":
            return paddleboards.return_board(conn, actor, args.id, returned_at=args.at)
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
            return dinghies.list_dinghies(conn)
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
            return dinghies.list_hires(conn)
        if action == "pickup":
            return dinghies.pickup_hire(conn, actor, args.id)
        if action == "return":
            return dinghies.return_hire(conn, actor, args.id)
        if action == "overdue":
            return dinghies.overdue_hires(conn, date.today())
        if action == "report":
            return dinghies.dinghies_report(conn, date.today())

    if command == "tour":
        if action == "add":
            return tours.create_tour(
                conn,
                actor,
                code=args.code,
                name=args.name,
                duration_minutes=args.duration_minutes,
                capacity=args.capacity,
                price_cents=args.price_cents,
            )
        if action == "list":
            return tours.list_tours(conn)
        if action == "show":
            return tours.get_tour(conn, args.id)
        if action == "schedule":
            return tours.schedule_departure(
                conn,
                actor,
                tour_id=args.tour,
                departs_at=args.departs,
            )
        if action == "departures":
            return tours.list_departures(conn)
        if action == "book":
            return tours.book_ticket(
                conn,
                actor,
                departure_id=args.departure,
                passenger_name=args.passenger,
                seats=args.seats,
            )
        if action == "tickets":
            return tours.list_tickets(conn)
        if action == "board":
            return tours.board_ticket(conn, actor, args.id)
        if action == "depart":
            return tours.depart_departure(conn, actor, args.id)
        if action == "report":
            return tours.tour_report(conn)

    if command == "boat-show":
        if action == "create":
            return boatshow.create_show(
                conn,
                actor,
                name=args.name,
                starts_on=args.starts,
                ends_on=args.ends,
            )
        if action == "list":
            return boatshow.list_shows(conn)
        if action == "show":
            return boatshow.get_show(conn, args.id)
        if action == "reserve":
            return boatshow.reserve_stand(
                conn,
                actor,
                show_id=args.show,
                exhibitor=args.exhibitor,
                stand_code=args.stand,
                area_m2=args.area_m2,
                price_cents=args.price_cents,
                customer_id=args.customer,
            )
        if action == "stands":
            return boatshow.list_stands(conn)
        if action == "confirm":
            return boatshow.confirm_stand(conn, actor, args.id)
        if action == "invoice":
            return boatshow.invoice_stand(conn, actor, stand_id=args.id, due_date=args.due)
        if action == "report":
            return boatshow.boat_show_report(conn)

    if command == "jetski":
        if action == "add":
            return jetski.create_jetski(
                conn,
                actor,
                code=args.code,
                hourly_cents=args.hourly_cents,
                fuel_percent=args.fuel_percent,
            )
        if action == "list":
            return jetski.list_jetskis(conn)
        if action == "show":
            return jetski.get_jetski(conn, args.id)
        if action == "hire":
            return jetski.hire_jetski(
                conn,
                actor,
                jetski_id=args.jetski,
                customer_id=args.customer,
                hired_at=args.at,
            )
        if action == "hires":
            return jetski.list_hires(conn)
        if action == "return":
            return jetski.return_jetski(
                conn,
                actor,
                args.id,
                fuel_in_percent=args.fuel_in_percent,
                returned_at=args.at,
            )
        if action == "overdue":
            return jetski.overdue_hires(conn)
        if action == "report":
            return jetski.jetski_report(conn)

    if command == "parasail":
        if action == "schedule":
            return parasailing.schedule_slot(
                conn,
                actor,
                departs_at=args.departs,
                capacity=args.capacity,
                price_cents=args.price_cents,
            )
        if action == "list":
            return parasailing.list_slots(conn)
        if action == "show":
            return parasailing.get_slot(conn, args.id)
        if action == "book":
            return parasailing.book_seats(
                conn,
                actor,
                slot_id=args.slot,
                passenger_name=args.passenger,
                seats=args.seats,
            )
        if action == "bookings":
            return parasailing.list_bookings(conn)
        if action == "board":
            return parasailing.board_booking(conn, actor, args.id)
        if action == "depart":
            return parasailing.depart_slot(conn, actor, args.id)
        if action == "report":
            return parasailing.parasailing_report(conn)

    raise ValidationError("unknown_command", f"unknown command: {command} {action}")
