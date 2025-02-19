"""CLI handlers: Credits, winter storage, regattas, deposits, dunning, dry stack, documents, credit
limits, pedestals, brokerage and service plans.
"""

from __future__ import annotations

import argparse
import sqlite3
from datetime import date

from moorwise import (
    brokerage,
    credit_limits,
    credits,
    deposits,
    documents,
    drystack,
    dunning,
    pedestals,
    regattas,
    service_plans,
    winter,
)
from moorwise.errors import ValidationError

MAX_CSV_BYTES = 64 * 1024 * 1024


COMMANDS = frozenset(
    {
        "credit",
        "winter",
        "regatta",
        "deposit",
        "dunning",
        "stack",
        "document",
        "credit-limit",
        "pedestal",
        "brokerage",
        "plan",
    }
)


def dispatch_finance(conn: sqlite3.Connection, actor: str, args: argparse.Namespace) -> object:
    command = args.command
    action = args.action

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
            return credits.list_credits(conn, limit=args.limit)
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
            return winter.list_spaces(conn, limit=args.limit)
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
            return winter.list_bookings(conn, limit=args.limit)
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
            return regattas.list_regattas(conn, limit=args.limit)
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
            return regattas.list_entries(conn, regatta_id=args.regatta_id, limit=args.limit)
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
            return deposits.list_deposits(conn, limit=args.limit)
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
            return dunning.list_notices(conn, limit=args.limit)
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
            return drystack.list_slots(conn, limit=args.limit)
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
            return drystack.list_bookings(conn, limit=args.limit)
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
            return drystack.list_moves(conn, limit=args.limit)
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
            return documents.list_documents(conn, limit=args.limit)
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
            return pedestals.list_pedestals(conn, limit=args.limit)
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
            return pedestals.list_assignments(conn, limit=args.limit)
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
            return brokerage.list_listings(conn, limit=args.limit)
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
            return brokerage.list_offers(conn, limit=args.limit)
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
            return service_plans.list_plans(conn, limit=args.limit)
        if action == "pause":
            return service_plans.pause_plan(conn, actor, args.id)
        if action == "resume":
            return service_plans.resume_plan(conn, actor, args.id)
        if action == "cancel":
            return service_plans.cancel_plan(conn, actor, args.id)
        if action == "generate":
            return service_plans.generate_visits(conn, actor, args.horizon)
        if action == "visits":
            return service_plans.list_visits(conn, limit=args.limit)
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

    raise ValidationError("unknown_command", f"unknown command: {command} {action}")
