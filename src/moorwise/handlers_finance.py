"""CLI handlers: Credits, winter and trailer storage, regattas, deposits,
dunning, dry stack, documents, credit limits, pedestals, brokerage and
service plans.
"""

from __future__ import annotations

import argparse
import sqlite3

from moorwise import (
    baitfreezers,
    battery_locker_reports,
    battery_lockers,
    battery_sessions,
    brokerage,
    credit_limits,
    credits,
    deposits,
    documents,
    drystack,
    dunning,
    kennels,
    pedestals,
    regattas,
    service_plans,
    trailers,
    winter,
)
from moorwise.errors import ValidationError
from moorwise.handlers_common import dispatch_route, route

COMMANDS = frozenset(
    "credit winter trailer bait-freezer kennel battery-locker regatta deposit dunning "
    "stack document "
    "credit-limit pedestal brokerage plan".split()
)


_ROUTES = {
    ("credit", "issue"): route(
        credits.issue_credit, "@actor", same="customer_id amount_cents reason invoice_id"
    ),
    ("credit", "list"): route(credits.list_credits, limit="limit"),
    ("credit", "show"): route(credits.get_credit, "id"),
    ("credit", "void"): route(credits.void_credit, "@actor", "id"),
    ("credit", "apply"): route(
        credits.apply_credit, "@actor", credit_id="id", invoice_id="invoice_id"
    ),
    ("credit", "allocate"): route(
        credits.allocate_payment,
        "@actor",
        same="customer_id amount_cents method",
        received_date="date",
    ),
    ("credit", "report"): route(credits.credits_report),
    ("winter", "space-add"): route(
        winter.create_space, "@actor", same="code max_length_cm max_beam_cm monthly_cents indoor"
    ),
    ("winter", "space-list"): route(winter.list_spaces, limit="limit"),
    ("winter", "space-status"): route(winter.set_space_status, "@actor", "id", "status"),
    ("winter", "book"): route(
        winter.book_winter, "@actor", same="space_id vessel_id", starts_on="starts", ends_on="ends"
    ),
    ("winter", "bookings"): route(winter.list_bookings, limit="limit"),
    ("winter", "invoice"): route(
        winter.invoice_booking_months, "@actor", booking_id="id", months="months", due_date="due"
    ),
    ("winter", "report"): route(winter.winter_report, "@today"),
    ("trailer", "bay-add"): route(
        trailers.create_bay,
        "@actor",
        same=(
            "code max_length_cm max_axles base_monthly_cents "
            "per_axle_monthly_cents per_metre_monthly_cents covered"
        ),
    ),
    ("trailer", "bays"): route(trailers.list_bays, limit="limit"),
    ("trailer", "show-bay"): route(trailers.get_bay, "id"),
    ("trailer", "bay-status"): route(trailers.set_bay_status, "@actor", "id", "status"),
    ("trailer", "quote"): route(trailers.quote_trailer, same="bay_id length_cm axles"),
    ("trailer", "book"): route(
        trailers.book_trailer,
        "@actor",
        same="bay_id customer_id plate length_cm axles vessel_id",
        starts_on="starts",
        ends_on="ends",
    ),
    ("trailer", "bookings"): route(trailers.list_bookings, limit="limit"),
    ("trailer", "show"): route(trailers.get_booking, "id"),
    ("trailer", "invoice"): route(
        trailers.invoice_booking_months,
        "@actor",
        booking_id="id",
        months="months",
        due_date="due",
    ),
    ("trailer", "report"): route(trailers.trailer_report, "@today"),
    ("bait-freezer", "add"): route(
        baitfreezers.create_locker,
        "@actor",
        same="code location capacity_kg setpoint_c_x10 monthly_cents deposit_cents",
    ),
    ("bait-freezer", "list"): route(baitfreezers.list_lockers, limit="limit"),
    ("bait-freezer", "show"): route(baitfreezers.get_locker, "id"),
    ("bait-freezer", "status"): route(baitfreezers.set_locker_status, "@actor", "id", "status"),
    ("bait-freezer", "rent"): route(
        baitfreezers.rent_locker,
        "@actor",
        same="locker_id customer_id contents declared_kg",
        starts_on="starts",
        ends_on="ends",
    ),
    ("bait-freezer", "rentals"): route(baitfreezers.list_rentals, limit="limit"),
    ("bait-freezer", "show-rental"): route(baitfreezers.get_rental, "id"),
    ("bait-freezer", "end"): route(baitfreezers.end_rental, "@actor", "id"),
    ("bait-freezer", "cancel"): route(baitfreezers.cancel_rental, "@actor", "id"),
    ("bait-freezer", "return-deposit"): route(baitfreezers.return_deposit, "@actor", "id"),
    ("bait-freezer", "forfeit-deposit"): route(baitfreezers.forfeit_deposit, "@actor", "id"),
    ("bait-freezer", "invoice"): route(
        baitfreezers.invoice_rental_months,
        "@actor",
        rental_id="id",
        months="months",
        due_date="due",
    ),
    ("bait-freezer", "record-temp"): route(
        baitfreezers.record_reading, "@actor", same="locker_id temperature_c_x10", recorded_at="at"
    ),
    ("bait-freezer", "readings"): route(baitfreezers.list_readings, limit="limit"),
    ("bait-freezer", "report"): route(baitfreezers.bait_freezers_report, "@today"),
    ("kennel", "add"): route(
        kennels.create_run,
        "@actor",
        same="code name species size max_weight_kg nightly_cents deposit_cents walk_cents",
    ),
    ("kennel", "list"): route(kennels.list_runs, same="status species limit"),
    ("kennel", "show"): route(kennels.get_run, "id"),
    ("kennel", "status"): route(kennels.set_run_status, "@actor", "id", "status"),
    ("kennel", "book"): route(
        kennels.book_kennel,
        "@actor",
        same="run_id customer_id pet_name species weight_kg walks_per_day care_notes",
        vaccination_expires_on="vaccination_expires",
        starts_on="starts",
        ends_on="ends",
    ),
    ("kennel", "bookings"): route(kennels.list_bookings, limit="limit"),
    ("kennel", "show-booking"): route(kennels.get_booking, "id"),
    ("kennel", "check-in"): route(kennels.check_in, "@actor", "id"),
    ("kennel", "check-out"): route(kennels.check_out, "@actor", "id"),
    ("kennel", "cancel"): route(kennels.cancel_booking, "@actor", "id"),
    ("kennel", "return-deposit"): route(kennels.return_deposit, "@actor", "id"),
    ("kennel", "forfeit-deposit"): route(kennels.forfeit_deposit, "@actor", "id"),
    ("kennel", "invoice"): route(
        kennels.invoice_booking, "@actor", booking_id="id", due_date="due"
    ),
    ("kennel", "record-care"): route(
        kennels.record_care, "@actor", same="booking_id kind notes", at="at"
    ),
    ("kennel", "care-logs"): route(kennels.list_care_logs, same="booking_id kind limit"),
    ("kennel", "overdue"): route(kennels.overdue_bookings, "@today", limit="limit"),
    ("kennel", "report"): route(kennels.kennels_report, "@today"),
    ("battery-locker", "add"): route(
        battery_lockers.create_locker,
        "@actor",
        same=(
            "code location connector max_watts max_battery_wh session_cents "
            "energy_cents_per_kwh deposit_cents"
        ),
    ),
    ("battery-locker", "list"): route(battery_lockers.list_lockers, same="status connector limit"),
    ("battery-locker", "show"): route(battery_lockers.get_locker, "id"),
    ("battery-locker", "status"): route(
        battery_lockers.set_locker_status, "@actor", "id", "status"
    ),
    ("battery-locker", "reprice"): route(
        battery_lockers.reprice_locker,
        "@actor",
        "id",
        same="session_cents energy_cents_per_kwh deposit_cents",
    ),
    ("battery-locker", "quote"): route(
        battery_lockers.quote_session,
        same="locker_id connector battery_wh start_percent target_percent",
    ),
    ("battery-locker", "book"): route(
        battery_sessions.book_session,
        "@actor",
        same=(
            "locker_id customer_id battery_serial connector battery_wh "
            "start_percent target_percent"
        ),
        starts_at="starts",
        ends_at="ends",
    ),
    ("battery-locker", "sessions"): route(
        battery_sessions.list_sessions, same="locker_id customer_id status limit"
    ),
    ("battery-locker", "show-session"): route(battery_sessions.get_session, "id"),
    ("battery-locker", "start"): route(battery_sessions.start_session, "@actor", "id"),
    ("battery-locker", "complete"): route(
        battery_sessions.complete_session, "@actor", "id", same="actual_wh final_percent"
    ),
    ("battery-locker", "cancel"): route(battery_sessions.cancel_session, "@actor", "id"),
    ("battery-locker", "return-deposit"): route(battery_sessions.return_deposit, "@actor", "id"),
    ("battery-locker", "forfeit-deposit"): route(battery_sessions.forfeit_deposit, "@actor", "id"),
    ("battery-locker", "invoice"): route(
        battery_sessions.invoice_session, "@actor", session_id="id", due_date="due"
    ),
    ("battery-locker", "record-reading"): route(
        battery_locker_reports.record_reading,
        "@actor",
        same="session_id percent temperature_c_x10 voltage_mv",
        recorded_at="at",
    ),
    ("battery-locker", "readings"): route(
        battery_locker_reports.list_readings, same="session_id alerts_only limit"
    ),
    ("battery-locker", "overdue"): route(battery_locker_reports.overdue_sessions, limit="limit"),
    ("battery-locker", "report"): route(battery_locker_reports.battery_lockers_report),
    ("regatta", "create"): route(
        regattas.create_regatta, "@actor", same="name entry_fee_cents max_entries", race_date="date"
    ),
    ("regatta", "list"): route(regattas.list_regattas, limit="limit"),
    ("regatta", "enter"): route(
        regattas.enter_regatta, "@actor", same="regatta_id vessel_id sail_number"
    ),
    ("regatta", "entries"): route(regattas.list_entries, same="regatta_id limit"),
    ("regatta", "withdraw"): route(regattas.withdraw_entry, "@actor", "id"),
    ("regatta", "result"): route(regattas.record_result, "@actor", "id", "seconds"),
    ("regatta", "dnf"): route(regattas.mark_dnf, "@actor", "id"),
    ("regatta", "invoice"): route(
        regattas.invoice_entry_fee, "@actor", entry_id="id", due_date="due"
    ),
    ("regatta", "results"): route(regattas.regatta_results, "regatta_id"),
    ("regatta", "report"): route(regattas.regattas_report),
    ("deposit", "hold"): route(
        deposits.hold_deposit, "@actor", same="customer_id source source_id amount_cents"
    ),
    ("deposit", "list"): route(deposits.list_deposits, limit="limit"),
    ("deposit", "show"): route(deposits.get_deposit, "id"),
    ("deposit", "return"): route(deposits.return_deposit, "@actor", "id", "amount_cents"),
    ("deposit", "forfeit"): route(
        deposits.forfeit_deposit, "@actor", "id", "amount_cents", "reason"
    ),
    ("deposit", "apply"): route(
        deposits.apply_deposit_to_invoice, "@actor", same="invoice_id amount_cents", deposit_id="id"
    ),
    ("deposit", "report"): route(deposits.deposits_report),
    ("dunning", "candidates"): route(dunning.dunning_candidates, "@today"),
    ("dunning", "run"): route(dunning.run_dunning, "@actor", "@today"),
    ("dunning", "list"): route(dunning.list_notices, limit="limit"),
    ("dunning", "report"): route(dunning.dunning_report),
    ("stack", "slot-add"): route(
        drystack.create_slot, "@actor", same="code level max_length_cm max_weight_kg monthly_cents"
    ),
    ("stack", "slot-list"): route(drystack.list_slots, limit="limit"),
    ("stack", "slot-status"): route(drystack.set_slot_status, "@actor", "id", "status"),
    ("stack", "book"): route(
        drystack.book_stack,
        "@actor",
        same="slot_id vessel_id",
        vessel_weight_kg="weight_kg",
        starts_on="starts",
        ends_on="ends",
    ),
    ("stack", "bookings"): route(drystack.list_bookings, limit="limit"),
    ("stack", "invoice"): route(
        drystack.invoice_booking_months, "@actor", booking_id="id", months="months", due_date="due"
    ),
    ("stack", "move"): route(
        drystack.record_move, "@actor", same="booking_id direction", moved_at="at"
    ),
    ("stack", "moves"): route(drystack.list_moves, limit="limit"),
    ("stack", "report"): route(drystack.drystack_report, "@today"),
    ("document", "add"): route(
        documents.add_document,
        "@actor",
        same="owner_kind owner_id reference",
        doc_kind="kind",
        issued_on="issued",
        expires_on="expires",
    ),
    ("document", "list"): route(documents.list_documents, limit="limit"),
    ("document", "show"): route(documents.get_document, "id"),
    ("document", "void"): route(documents.void_document, "@actor", "id"),
    ("document", "expiring"): route(documents.expiring_documents, "@today"),
    ("document", "expired"): route(documents.expired_documents, "@today"),
    ("document", "compliance"): route(documents.vessel_compliance, "vessel_id", "@today"),
    ("document", "report"): route(documents.documents_report, "@today"),
    ("credit-limit", "set"): route(
        credit_limits.set_credit_limit, "@actor", same="customer_id limit_cents"
    ),
    ("credit-limit", "show"): route(credit_limits.get_credit_limit, "customer_id"),
    ("credit-limit", "hold"): route(credit_limits.place_hold, "@actor", same="customer_id reason"),
    ("credit-limit", "release"): route(
        credit_limits.release_hold, "@actor", customer_id="customer_id"
    ),
    ("credit-limit", "check"): route(credit_limits.check_credit, "customer_id", "additional_cents"),
    ("credit-limit", "report"): route(credit_limits.credit_report),
    ("pedestal", "add"): route(pedestals.create_pedestal, "@actor", same="code amps berth_id"),
    ("pedestal", "list"): route(pedestals.list_pedestals, limit="limit"),
    ("pedestal", "status"): route(pedestals.set_pedestal_status, "@actor", "id", "status"),
    ("pedestal", "assign"): route(
        pedestals.assign_pedestal,
        "@actor",
        same="pedestal_id vessel_id vessel_amps daily_cents",
        starts_on="starts",
        ends_on="ends",
    ),
    ("pedestal", "assignments"): route(pedestals.list_assignments, limit="limit"),
    ("pedestal", "end"): route(pedestals.end_assignment, "@actor", "id"),
    ("pedestal", "cancel"): route(pedestals.cancel_assignment, "@actor", "id"),
    ("pedestal", "invoice"): route(
        pedestals.invoice_assignment, "@actor", assignment_id="id", due_date="due"
    ),
    ("pedestal", "report"): route(pedestals.pedestals_report, "@today"),
    ("brokerage", "list-vessel"): route(
        brokerage.create_listing,
        "@actor",
        same="vessel_id asking_cents",
        commission_bp="commission_basis_points",
    ),
    ("brokerage", "listings"): route(brokerage.list_listings, limit="limit"),
    ("brokerage", "show"): route(brokerage.get_listing, "id"),
    ("brokerage", "withdraw"): route(brokerage.withdraw_listing, "@actor", "id"),
    ("brokerage", "offer"): route(
        brokerage.make_offer, "@actor", same="listing_id amount_cents", buyer_customer_id="buyer_id"
    ),
    ("brokerage", "offers"): route(brokerage.list_offers, limit="limit"),
    ("brokerage", "accept"): route(brokerage.accept_offer, "@actor", "id"),
    ("brokerage", "reject"): route(brokerage.reject_offer, "@actor", "id"),
    ("brokerage", "withdraw-offer"): route(brokerage.withdraw_offer, "@actor", "id"),
    ("brokerage", "sell"): route(
        brokerage.complete_sale, "@actor", listing_id="id", sale_cents="sale_cents", due_date="due"
    ),
    ("brokerage", "report"): route(brokerage.brokerage_report),
    ("plan", "create"): route(
        service_plans.create_plan,
        "@actor",
        same="vessel_id name interval_days price_cents",
        starts_on="starts",
    ),
    ("plan", "list"): route(service_plans.list_plans, limit="limit"),
    ("plan", "pause"): route(service_plans.pause_plan, "@actor", "id"),
    ("plan", "resume"): route(service_plans.resume_plan, "@actor", "id"),
    ("plan", "cancel"): route(service_plans.cancel_plan, "@actor", "id"),
    ("plan", "generate"): route(service_plans.generate_visits, "@actor", "horizon"),
    ("plan", "visits"): route(service_plans.list_visits, limit="limit"),
    ("plan", "due"): route(service_plans.due_visits, "@today"),
    ("plan", "complete"): route(service_plans.complete_visit, "@actor", "id", "date"),
    ("plan", "skip"): route(service_plans.skip_visit, "@actor", "id"),
    ("plan", "invoice"): route(
        service_plans.invoice_visit, "@actor", visit_id="id", due_date="due"
    ),
    ("plan", "report"): route(service_plans.service_plans_report, "@today"),
}


def dispatch_finance(conn: sqlite3.Connection, actor: str, args: argparse.Namespace) -> object:
    command = args.command
    action = args.action
    routed, payload = dispatch_route(_ROUTES, conn, actor, args)
    if routed:
        return payload

    if command == "winter" and action in ("store", "launch", "cancel"):
        targets = {
            "store": "stored",
            "launch": "launched",
            "cancel": "cancelled",
        }
        return winter.transition_booking(conn, actor, args.id, targets[action])

    if command == "trailer" and action in ("store", "collect", "cancel"):
        targets = {
            "store": "stored",
            "collect": "collected",
            "cancel": "cancelled",
        }
        return trailers.transition_booking(conn, actor, args.id, targets[action])

    if command == "regatta" and action in ("close", "finish", "cancel"):
        targets = {
            "close": "closed",
            "finish": "finished",
            "cancel": "cancelled",
        }
        return regattas.transition_regatta(conn, actor, args.id, targets[action])

    if command == "stack" and action in ("store", "launch", "cancel"):
        targets = {"store": "stored", "launch": "launched", "cancel": "cancelled"}
        return drystack.transition_booking(conn, actor, args.id, targets[action])

    raise ValidationError("unknown_command", f"unknown command: {command} {action}")
