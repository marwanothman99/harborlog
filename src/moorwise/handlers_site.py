"""CLI handlers: Waste, keys, charters, sublets, storm preparation, memberships, bank
reconciliation, incidents, tenders, visitors, actors and surveys.
"""

from __future__ import annotations

import argparse
import sqlite3
from datetime import date, datetime, timezone

from moorwise import (
    actors,
    charters,
    incidents,
    keys,
    memberships,
    reconciliation,
    storm,
    sublets,
    surveys,
    tenders,
    visitors,
    waste,
)
from moorwise.errors import ValidationError

MAX_CSV_BYTES = 64 * 1024 * 1024


COMMANDS = frozenset(
    {
        "waste",
        "key",
        "charter",
        "sublet",
        "storm",
        "membership",
        "bank",
        "incident",
        "tender",
        "visitor",
        "actor",
        "survey",
    }
)


def dispatch_site(conn: sqlite3.Connection, actor: str, args: argparse.Namespace) -> object:
    command = args.command
    action = args.action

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
            return waste.list_containers(conn, limit=args.limit)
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
            return waste.list_deposits(conn, limit=args.limit)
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
            return waste.list_collections(conn, limit=args.limit)
        if action == "remove":
            return waste.remove_container(conn, actor, args.id)
        if action == "report":
            return waste.waste_report(conn)

    if command == "key":
        if action == "add":
            return keys.create_key(conn, actor, code=args.code, kind=args.kind)
        if action == "list":
            return keys.list_keys(conn, limit=args.limit)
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
            return keys.list_issues(conn, limit=args.limit)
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
            return charters.list_boats(conn, limit=args.limit)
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
            return charters.list_bookings(conn, limit=args.limit)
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
            return sublets.list_sublets(conn, limit=args.limit)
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
            return storm.list_events(conn, limit=args.limit)
        if action in ("warning", "passed", "cancel"):
            target = "cancelled" if action == "cancel" else action
            return storm.transition_event(conn, actor, args.id, target)
        if action == "generate":
            return storm.generate_actions(conn, actor, args.event_id)
        if action == "actions":
            return storm.list_actions(conn, limit=args.limit)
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
            return memberships.list_tiers(conn, limit=args.limit)
        if action == "join":
            return memberships.join_membership(
                conn,
                actor,
                customer_id=args.customer_id,
                tier_id=args.tier_id,
                starts_on=args.starts,
            )
        if action == "list":
            return memberships.list_memberships(conn, limit=args.limit)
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
            return reconciliation.list_bank_lines(conn, limit=args.limit)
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
            return incidents.list_incidents(conn, limit=args.limit)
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
            return tenders.list_spots(conn, limit=args.limit)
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
            return tenders.list_assignments(conn, limit=args.limit)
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
            return visitors.list_visitors(conn, limit=args.limit)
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
            return actors.list_actors(conn, limit=args.limit)
        if action == "show":
            return actors.get_actor(conn, args.name)
        if action == "role":
            return actors.set_actor_role(conn, actor, args.name, args.role)
        if action == "deactivate":
            return actors.deactivate_actor(conn, actor, args.name)
        if action == "reactivate":
            return actors.reactivate_actor(conn, actor, args.name)
        if action == "set-token":
            return actors.set_actor_token(conn, actor, args.name, args.token)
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
            return surveys.list_surveys(conn, limit=args.limit)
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

    raise ValidationError("unknown_command", f"unknown command: {command} {action}")
