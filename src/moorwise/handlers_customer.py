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
    icebait,
    icebait_sales,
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
from moorwise.handlers_common import dispatch_route, route

COMMANDS = frozenset(
    "parking claim comm quote inspection giftcard loyalty weather rental cleaning "
    "patrol shop ice-bait laundry".split()
)


_ROUTES = {
    ("parking", "zone-add"): route(parking.create_zone, "@actor", same="code capacity daily_cents"),
    ("parking", "zones"): route(parking.list_zones, limit="limit"),
    ("parking", "zone-status"): route(parking.set_zone_status, "@actor", "id", "status"),
    ("parking", "issue"): route(
        parking.issue_permit,
        "@actor",
        same="zone_id customer_id plate",
        starts_on="starts",
        ends_on="ends",
    ),
    ("parking", "permits"): route(parking.list_permits, limit="limit"),
    ("parking", "show"): route(parking.get_permit, "id"),
    ("parking", "end"): route(parking.end_permit, "@actor", "id"),
    ("parking", "cancel"): route(parking.cancel_permit, "@actor", "id"),
    ("parking", "invoice"): route(parking.invoice_permit, "@actor", permit_id="id", due_date="due"),
    ("parking", "report"): route(parking.parking_report, "@today"),
    ("claim", "file"): route(
        claims.file_claim,
        "@actor",
        same="vessel_id incident_on description claimed_cents deductible_cents filed_on",
        policy_number="policy",
    ),
    ("claim", "list"): route(claims.list_claims, limit="limit"),
    ("claim", "show"): route(claims.get_claim, "id"),
    ("claim", "review"): route(claims.start_review, "@actor", "id"),
    ("claim", "approve"): route(claims.approve_claim, "@actor", "id", "approved_cents"),
    ("claim", "deny"): route(claims.deny_claim, "@actor", "id", "reason"),
    ("claim", "pay"): route(
        claims.record_claim_payment, "@actor", same="amount_cents paid_on", claim_id="id"
    ),
    ("claim", "payments"): route(claims.list_claim_payments, "id", limit="limit"),
    ("claim", "close"): route(claims.close_claim, "@actor", "id"),
    ("claim", "report"): route(claims.claims_report),
    ("comm", "log"): route(
        comms.log_comm,
        "@actor",
        same="customer_id channel direction subject",
        follow_up_on="follow_up",
    ),
    ("comm", "list"): route(comms.list_comms, limit="limit"),
    ("comm", "show"): route(comms.get_comm, "id"),
    ("comm", "done"): route(comms.mark_done, "@actor", "id"),
    ("comm", "due"): route(comms.due_follow_ups, "@today"),
    ("comm", "preference"): route(comms.get_preference, "customer_id"),
    ("comm", "set-preference"): route(
        comms.set_preference,
        "@actor",
        "customer_id",
        preferred_channel="channel",
        marketing_opt_in="marketing_opt_in",
    ),
    ("comm", "report"): route(comms.comms_report),
    ("quote", "list"): route(quotes.list_quotes, limit="limit"),
    ("quote", "show"): route(quotes.get_quote, "id"),
    ("quote", "accept"): route(quotes.accept_quote, "@actor", "id"),
    ("quote", "expire"): route(quotes.expire_quotes, "@actor"),
    ("quote", "convert"): route(quotes.convert_quote, "@actor", "id", vessel_id="vessel_id"),
    ("quote", "report"): route(quotes.quotes_report),
    ("inspection", "schedule"): route(
        inspections.schedule_inspection,
        "@actor",
        same="area inspector interval_days",
        inspected_on="date",
    ),
    ("inspection", "list"): route(inspections.list_inspections, limit="limit"),
    ("inspection", "show"): route(inspections.get_inspection, "id"),
    ("inspection", "item"): route(
        inspections.record_item,
        "@actor",
        "id",
        same="result corrective_action",
        item="name",
        due_on="due",
    ),
    ("inspection", "complete"): route(inspections.complete_inspection, "@actor", "id"),
    ("inspection", "resolve-item"): route(inspections.resolve_item, "@actor", "id"),
    ("inspection", "overdue"): route(inspections.overdue_corrective_actions, "@today"),
    ("inspection", "due"): route(inspections.due_inspections, "@today"),
    ("inspection", "report"): route(inspections.inspections_report, "@today"),
    ("giftcard", "issue"): route(
        giftcards.issue_gift_card,
        "@actor",
        same="amount_cents code",
        expires_on="expires",
        purchased_by_customer_id="customer_id",
    ),
    ("giftcard", "list"): route(giftcards.list_gift_cards, limit="limit"),
    ("giftcard", "show"): route(giftcards.get_gift_card, "id"),
    ("giftcard", "redeem"): route(
        giftcards.redeem_gift_card, "@actor", same="invoice_id amount_cents", card_id="id"
    ),
    ("giftcard", "cancel"): route(giftcards.cancel_gift_card, "@actor", "id"),
    ("giftcard", "expire"): route(giftcards.expire_gift_cards, "@actor"),
    ("giftcard", "redemptions"): route(giftcards.list_redemptions, "id", limit="limit"),
    ("giftcard", "report"): route(giftcards.gift_cards_report),
    ("loyalty", "earn"): route(loyalty.earn_points, "@actor", same="customer_id invoice_id"),
    ("loyalty", "redeem"): route(loyalty.redeem_points, "@actor", same="customer_id points"),
    ("loyalty", "adjust"): route(
        loyalty.adjust_points, "@actor", same="customer_id points reference"
    ),
    ("loyalty", "account"): route(loyalty.get_account, "customer_id"),
    ("loyalty", "accounts"): route(loyalty.list_accounts, limit="limit"),
    ("loyalty", "events"): route(loyalty.list_events, limit="limit"),
    ("loyalty", "report"): route(loyalty.loyalty_report),
    ("weather", "record"): route(
        weather.record_reading,
        "@actor",
        same="wind_knots gust_knots direction_deg visibility_m",
        observed_at="observed",
        pressure_hpa_x10="pressure_x10",
        temperature_c_x10="temperature_x10",
    ),
    ("weather", "list"): route(weather.list_readings, limit="limit"),
    ("weather", "gale-days"): route(weather.gale_days, "month"),
    ("weather", "report"): route(weather.weather_report),
    ("rental", "equipment-add"): route(
        rentals.create_equipment, "@actor", same="code name kind daily_cents deposit_cents"
    ),
    ("rental", "equipment"): route(rentals.list_equipment, limit="limit"),
    ("rental", "equipment-status"): route(rentals.set_equipment_status, "@actor", "id", "status"),
    ("rental", "book"): route(
        rentals.book_rental,
        "@actor",
        same="equipment_id customer_id",
        starts_on="starts",
        ends_on="ends",
    ),
    ("rental", "list"): route(rentals.list_rentals, limit="limit"),
    ("rental", "show"): route(rentals.get_rental, "id"),
    ("rental", "checkout"): route(rentals.checkout_rental, "@actor", "id"),
    ("rental", "return"): route(rentals.return_rental, "@actor", "id"),
    ("rental", "cancel"): route(rentals.cancel_rental, "@actor", "id"),
    ("rental", "invoice"): route(rentals.invoice_rental, "@actor", rental_id="id", due_date="due"),
    ("rental", "overdue"): route(rentals.overdue_rentals, "@today"),
    ("rental", "report"): route(rentals.rentals_report, "@today"),
    ("cleaning", "plan-add"): route(
        cleaning.create_plan,
        "@actor",
        same="vessel_id frequency_days price_cents",
        starts_on="starts",
    ),
    ("cleaning", "plans"): route(cleaning.list_plans, limit="limit"),
    ("cleaning", "generate"): route(cleaning.generate_jobs, "@actor", "horizon"),
    ("cleaning", "jobs"): route(cleaning.list_jobs, limit="limit"),
    ("cleaning", "show"): route(cleaning.get_job, "id"),
    ("cleaning", "complete"): route(cleaning.complete_job, "@actor", "id"),
    ("cleaning", "skip"): route(cleaning.skip_job, "@actor", "id"),
    ("cleaning", "cancel"): route(cleaning.cancel_job, "@actor", "id"),
    ("cleaning", "invoice"): route(cleaning.invoice_job, "@actor", job_id="id", due_date="due"),
    ("cleaning", "overdue"): route(cleaning.overdue_jobs, "@today"),
    ("cleaning", "report"): route(cleaning.cleaning_report, "@today"),
    ("patrol", "route-add"): route(
        patrols.create_route, "@actor", same="code name", checkpoints_count="checkpoints"
    ),
    ("patrol", "routes"): route(patrols.list_routes, limit="limit"),
    ("patrol", "start"): route(
        patrols.start_patrol, "@actor", same="route_id staff_id", started_at="started"
    ),
    ("patrol", "list"): route(patrols.list_patrols, limit="limit"),
    ("patrol", "show"): route(patrols.get_patrol, "id"),
    ("patrol", "checkpoint"): route(
        patrols.check_checkpoint, "@actor", "id", checkpoint="checkpoint", checked_at="checked"
    ),
    ("patrol", "checks"): route(patrols.list_checks, "id", limit="limit"),
    ("patrol", "complete"): route(patrols.complete_patrol, "@actor", "id", ended_at="ended"),
    ("patrol", "abandon"): route(patrols.abandon_patrol, "@actor", "id"),
    ("patrol", "report"): route(patrols.patrols_report),
    ("shop", "product-add"): route(
        chandlery.create_product, "@actor", same="sku name price_cents stock reorder_level"
    ),
    ("shop", "products"): route(chandlery.list_products, limit="limit"),
    ("shop", "restock"): route(chandlery.restock, "@actor", "id", "quantity"),
    ("shop", "low-stock"): route(chandlery.low_stock),
    ("shop", "sales"): route(chandlery.list_sales, limit="limit"),
    ("shop", "show"): route(chandlery.get_sale, "id"),
    ("shop", "refund"): route(chandlery.refund_sale, "@actor", "id"),
    ("shop", "report"): route(chandlery.sales_report),
    ("ice-bait", "item-add"): route(
        icebait.create_item, "@actor", same="code name kind unit price_cents reorder_level"
    ),
    ("ice-bait", "items"): route(icebait.list_items, limit="limit"),
    ("ice-bait", "item-status"): route(icebait.set_item_status, "@actor", "id", "status"),
    ("ice-bait", "price"): route(icebait.set_price, "@actor", "id", "price_cents"),
    ("ice-bait", "receive"): route(
        icebait.receive_batch,
        "@actor",
        same="item_id batch_code quantity cost_cents",
        received_on="received",
        expires_on="expires",
    ),
    ("ice-bait", "batches"): route(icebait.list_batches, limit="limit"),
    ("ice-bait", "discard"): route(icebait.discard_batch, "@actor", "id", reason="reason"),
    ("ice-bait", "sales"): route(icebait_sales.list_sales, limit="limit"),
    ("ice-bait", "show"): route(icebait_sales.get_sale, "id"),
    ("ice-bait", "refund"): route(icebait_sales.refund_sale, "@actor", "id"),
    ("ice-bait", "invoice"): route(icebait_sales.invoice_sale, "@actor", "id", due_date="due"),
    ("ice-bait", "report"): route(icebait_sales.bait_report),
    ("laundry", "machine-add"): route(
        laundry.create_machine, "@actor", same="code kind price_cents cycle_minutes"
    ),
    ("laundry", "machines"): route(laundry.list_machines, limit="limit"),
    ("laundry", "machine-status"): route(laundry.set_machine_status, "@actor", "id", "status"),
    ("laundry", "start"): route(
        laundry.start_cycle, "@actor", same="machine_id customer_id", started_at="started"
    ),
    ("laundry", "cycles"): route(laundry.list_cycles, limit="limit"),
    ("laundry", "show"): route(laundry.get_cycle, "id"),
    ("laundry", "complete"): route(laundry.complete_cycle, "@actor", "id"),
    ("laundry", "cancel"): route(laundry.cancel_cycle, "@actor", "id"),
    ("laundry", "complete-due"): route(laundry.complete_due_cycles, "@actor"),
    ("laundry", "invoice"): route(
        laundry.invoice_cycles, "@actor", customer_id="customer_id", due_date="due"
    ),
    ("laundry", "report"): route(laundry.laundry_report),
}


def dispatch_customer(conn: sqlite3.Connection, actor: str, args: argparse.Namespace) -> object:
    command = args.command
    action = args.action
    routed, payload = dispatch_route(_ROUTES, conn, actor, args)
    if routed:
        return payload

    if command == "parking" and action == "occupancy":
        return parking.zone_occupancy(conn, args.zone_id, date.fromisoformat(args.date))

    if command == "quote" and action == "create":
        return quotes.create_quote(
            conn,
            actor,
            berth_id=args.berth_id,
            vessel_length_cm=args.vessel_length_cm,
            starts_on=args.starts,
            ends_on=args.ends,
            customer_id=args.customer_id or None,
        )

    if command == "weather" and action == "daily":
        return weather.daily_summary(conn, date.fromisoformat(args.date))

    if command == "shop" and action == "sell":
        lines = []
        for raw in args.line:
            product, _, quantity = raw.partition(":")
            lines.append((int(product), int(quantity)))
        return chandlery.sell(conn, actor, lines=lines, customer_id=args.customer_id)

    if command == "ice-bait" and action == "sell":
        lines = []
        for raw in args.line:
            item, _, quantity = raw.partition(":")
            lines.append((int(item), int(quantity)))
        return icebait_sales.sell(
            conn, actor, lines=lines, customer_id=args.customer_id, sold_on=args.sold_on
        )

    if command == "ice-bait" and action == "expire":
        as_of = date.fromisoformat(args.as_of) if args.as_of else None
        return icebait.expire_batches(conn, actor, as_of=as_of)

    raise ValidationError("unknown_command", f"unknown command: {command} {action}")
