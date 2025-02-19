"""CLI handlers: Parking, claims, communications, quotes, inspections, gift cards, loyalty,
weather, rentals, cleaning, patrols, shop and laundry.
"""

from __future__ import annotations

import argparse
import sqlite3
from datetime import date

from moorwise import (
    chandlery,
    claims,
    cleaning,
    comms,
    giftcards,
    inspections,
    laundry,
    loyalty,
    parking,
    patrols,
    quotes,
    rentals,
    weather,
)
from moorwise.errors import ValidationError

MAX_CSV_BYTES = 64 * 1024 * 1024


COMMANDS = frozenset(
    {
        "parking",
        "claim",
        "comm",
        "quote",
        "inspection",
        "giftcard",
        "loyalty",
        "weather",
        "rental",
        "cleaning",
        "patrol",
        "shop",
        "laundry",
    }
)


def dispatch_customer(conn: sqlite3.Connection, actor: str, args: argparse.Namespace) -> object:
    command = args.command
    action = args.action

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
            return parking.list_zones(conn, limit=args.limit)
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
            return parking.list_permits(conn, limit=args.limit)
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
            return claims.list_claims(conn, limit=args.limit)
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
            return claims.list_claim_payments(conn, args.id, limit=args.limit)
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
            return comms.list_comms(conn, limit=args.limit)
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
            return quotes.list_quotes(conn, limit=args.limit)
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
            return inspections.list_inspections(conn, limit=args.limit)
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
            return giftcards.list_gift_cards(conn, limit=args.limit)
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
            return giftcards.list_redemptions(conn, args.id, limit=args.limit)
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
            return loyalty.list_accounts(conn, limit=args.limit)
        if action == "events":
            return loyalty.list_events(conn, limit=args.limit)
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
            return weather.list_readings(conn, limit=args.limit)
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
            return rentals.list_equipment(conn, limit=args.limit)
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
            return rentals.list_rentals(conn, limit=args.limit)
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
            return cleaning.list_plans(conn, limit=args.limit)
        if action == "generate":
            return cleaning.generate_jobs(conn, actor, args.horizon)
        if action == "jobs":
            return cleaning.list_jobs(conn, limit=args.limit)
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
            return patrols.list_routes(conn, limit=args.limit)
        if action == "start":
            return patrols.start_patrol(
                conn,
                actor,
                route_id=args.route_id,
                staff_id=args.staff_id,
                started_at=args.started,
            )
        if action == "list":
            return patrols.list_patrols(conn, limit=args.limit)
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
            return patrols.list_checks(conn, args.id, limit=args.limit)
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
            return chandlery.list_products(conn, limit=args.limit)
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
            return chandlery.list_sales(conn, limit=args.limit)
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
            return laundry.list_machines(conn, limit=args.limit)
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
            return laundry.list_cycles(conn, limit=args.limit)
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

    raise ValidationError("unknown_command", f"unknown command: {command} {action}")
