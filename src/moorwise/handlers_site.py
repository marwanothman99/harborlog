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
    cinema,
    cinema_reports,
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
from moorwise.handlers_common import dispatch_route, route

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
        "cinema",
    }
)


_ROUTES = {
    ("waste", "container-add"): route(
        waste.create_container,
        "@actor",
        code="code",
        waste_kind="kind",
        capacity_litres="capacity_litres",
    ),
    ("waste", "containers"): route(waste.list_containers, limit="limit"),
    ("waste", "status"): route(waste.waste_status),
    ("waste", "deposit"): route(
        waste.record_deposit,
        "@actor",
        container_id="container_id",
        litres="litres",
        deposited_on="date",
        vessel_id="vessel_id",
    ),
    ("waste", "deposits"): route(waste.list_deposits, limit="limit"),
    ("waste", "collect"): route(
        waste.record_collection,
        "@actor",
        container_id="container_id",
        litres="litres",
        collector="collector",
        collected_on="date",
        manifest_ref="manifest",
    ),
    ("waste", "collections"): route(waste.list_collections, limit="limit"),
    ("waste", "remove"): route(waste.remove_container, "@actor", "id"),
    ("waste", "report"): route(waste.waste_report),
    ("key", "add"): route(keys.create_key, "@actor", code="code", kind="kind"),
    ("key", "list"): route(keys.list_keys, limit="limit"),
    ("key", "issue"): route(
        keys.issue_key,
        "@actor",
        key_id="key_id",
        customer_id="customer_id",
        issued_on="issued",
        due_on="due",
        deposit_cents="deposit_cents",
    ),
    ("key", "issues"): route(keys.list_issues, limit="limit"),
    ("key", "return"): route(keys.return_key, "@actor", "id"),
    ("key", "lost"): route(keys.mark_lost, "@actor", "id"),
    ("key", "retire"): route(keys.retire_key, "@actor", "id"),
    ("key", "overdue"): route(keys.overdue_issues, "@today"),
    ("key", "report"): route(keys.keys_report, "@today"),
    ("charter", "boat-add"): route(
        charters.create_boat,
        "@actor",
        vessel_id="vessel_id",
        hourly_cents="hourly_cents",
        max_guests="max_guests",
        captain_required="captain_required",
    ),
    ("charter", "boats"): route(charters.list_boats, limit="limit"),
    ("charter", "boat-status"): route(charters.set_boat_status, "@actor", "id", "status"),
    ("charter", "book"): route(
        charters.book_charter,
        "@actor",
        boat_id="boat_id",
        customer_id="customer_id",
        starts_at="starts",
        ends_at="ends",
        guests="guests",
        captain_name="captain",
    ),
    ("charter", "bookings"): route(charters.list_bookings, limit="limit"),
    ("charter", "invoice"): route(
        charters.invoice_booking, "@actor", booking_id="id", due_date="due"
    ),
    ("charter", "report"): route(charters.charters_report),
    ("sublet", "request"): route(
        sublets.request_sublet,
        "@actor",
        contract_id="contract_id",
        subtenant_customer_id="subtenant_id",
        vessel_id="vessel_id",
        starts_on="starts",
        ends_on="ends",
        monthly_cents="monthly_cents",
        marina_fee_basis_points="marina_fee_basis_points",
    ),
    ("sublet", "list"): route(sublets.list_sublets, limit="limit"),
    ("sublet", "show"): route(sublets.get_sublet, "id"),
    ("sublet", "approve"): route(sublets.approve_sublet, "@actor", "id"),
    ("sublet", "reject"): route(sublets.reject_sublet, "@actor", "id"),
    ("sublet", "activate"): route(sublets.activate_sublet, "@actor", "id"),
    ("sublet", "end"): route(sublets.end_sublet, "@actor", "id"),
    ("sublet", "cancel"): route(sublets.cancel_sublet, "@actor", "id"),
    ("sublet", "invoice"): route(
        sublets.invoice_sublet_months, "@actor", sublet_id="id", months="months", due_date="due"
    ),
    ("sublet", "report"): route(sublets.sublets_report),
    ("storm", "event"): route(
        storm.create_event, "@actor", name="name", forecast_landfall="landfall", category="category"
    ),
    ("storm", "events"): route(storm.list_events, limit="limit"),
    ("storm", "generate"): route(storm.generate_actions, "@actor", "event_id"),
    ("storm", "actions"): route(storm.list_actions, limit="limit"),
    ("storm", "done"): route(storm.complete_action, "@actor", "id"),
    ("storm", "skip"): route(storm.skip_action, "@actor", "id"),
    ("storm", "readiness"): route(storm.storm_readiness, "event_id"),
    ("storm", "report"): route(storm.storm_report),
    ("membership", "tier-add"): route(
        memberships.create_tier,
        "@actor",
        code="code",
        name="name",
        annual_cents="annual_cents",
        discount_bp="discount_basis_points",
        guest_passes_per_year="guest_passes",
    ),
    ("membership", "tiers"): route(memberships.list_tiers, limit="limit"),
    ("membership", "join"): route(
        memberships.join_membership,
        "@actor",
        customer_id="customer_id",
        tier_id="tier_id",
        starts_on="starts",
    ),
    ("membership", "list"): route(memberships.list_memberships, limit="limit"),
    ("membership", "renew"): route(memberships.renew_membership, "@actor", "id"),
    ("membership", "cancel"): route(memberships.cancel_membership, "@actor", "id"),
    ("membership", "guest-pass"): route(memberships.use_guest_pass, "@actor", "id"),
    ("membership", "expire"): route(memberships.expire_memberships, "@actor", "@today"),
    ("membership", "report"): route(memberships.memberships_report),
    ("bank", "lines"): route(reconciliation.list_bank_lines, limit="limit"),
    ("bank", "auto-match"): route(reconciliation.auto_match, "@actor"),
    ("bank", "match"): route(reconciliation.manual_match, "@actor", "id", "payment_id"),
    ("bank", "ignore"): route(reconciliation.ignore_line, "@actor", "id"),
    ("bank", "report"): route(reconciliation.reconciliation_report),
    ("incident", "report-new"): route(
        incidents.report_incident,
        "@actor",
        kind="kind",
        severity="severity",
        title="title",
        berth_id="berth_id",
        vessel_id="vessel_id",
    ),
    ("incident", "list"): route(incidents.list_incidents, limit="limit"),
    ("incident", "show"): route(incidents.get_incident, "id"),
    ("incident", "note"): route(incidents.add_note, "@actor", "id", "text"),
    ("incident", "open"): route(incidents.open_incidents_by_severity),
    ("incident", "report"): route(incidents.incidents_report),
    ("tender", "spot-add"): route(
        tenders.create_spot,
        "@actor",
        code="code",
        max_length_cm="max_length_cm",
        monthly_cents="monthly_cents",
    ),
    ("tender", "spots"): route(tenders.list_spots, limit="limit"),
    ("tender", "spot-status"): route(tenders.set_spot_status, "@actor", "id", "status"),
    ("tender", "assign"): route(
        tenders.assign_tender,
        "@actor",
        spot_id="spot_id",
        customer_id="customer_id",
        tender_name="name",
        length_cm="length_cm",
        starts_on="starts",
        ends_on="ends",
    ),
    ("tender", "assignments"): route(tenders.list_assignments, limit="limit"),
    ("tender", "end"): route(tenders.end_assignment, "@actor", "id"),
    ("tender", "cancel"): route(tenders.cancel_assignment, "@actor", "id"),
    ("tender", "invoice"): route(
        tenders.invoice_assignment_months,
        "@actor",
        assignment_id="id",
        months="months",
        due_date="due",
    ),
    ("tender", "report"): route(tenders.tenders_report, "@today"),
    ("visitor", "register"): route(
        visitors.register_visitor,
        "@actor",
        vessel_name="vessel_name",
        registration="registration",
        owner_name="owner_name",
        length_cm="length_cm",
        beam_cm="beam_cm",
        draft_cm="draft_cm",
        arrived_on="arrived",
        nightly_cents="nightly_cents",
    ),
    ("visitor", "list"): route(visitors.list_visitors, limit="limit"),
    ("visitor", "show"): route(visitors.get_visitor, "id"),
    ("visitor", "assign"): route(
        visitors.assign_berth, "@actor", "id", "berth_id", departs_on="departs"
    ),
    ("visitor", "arrive"): route(visitors.arrive, "@actor", "id"),
    ("visitor", "depart"): route(visitors.depart, "@actor", "id", "date"),
    ("visitor", "cancel"): route(visitors.cancel_visitor, "@actor", "id"),
    ("visitor", "invoice"): route(
        visitors.invoice_visitor, "@actor", "id", customer_id="customer_id", due_date="due"
    ),
    ("visitor", "report"): route(visitors.visitors_report),
    ("actor", "register"): route(actors.register_actor, "@actor", name="name", role="role"),
    ("actor", "list"): route(actors.list_actors, limit="limit"),
    ("actor", "show"): route(actors.get_actor, "name"),
    ("actor", "role"): route(actors.set_actor_role, "@actor", "name", "role"),
    ("actor", "deactivate"): route(actors.deactivate_actor, "@actor", "name"),
    ("actor", "reactivate"): route(actors.reactivate_actor, "@actor", "name"),
    ("actor", "set-token"): route(
        actors.set_actor_token, "@actor", "name", "token", expires_on="expires_on"
    ),
    ("actor", "clear-token"): route(actors.clear_actor_token, "@actor", "name"),
    ("actor", "report"): route(actors.actors_report),
    ("survey", "add"): route(
        surveys.create_survey,
        "@actor",
        vessel_id="vessel_id",
        surveyor="surveyor",
        surveyed_on="date",
        overall_rating="rating",
    ),
    ("survey", "list"): route(surveys.list_surveys, limit="limit"),
    ("survey", "show"): route(surveys.get_survey, "id"),
    ("survey", "finding"): route(
        surveys.add_finding,
        "@actor",
        "id",
        area="area",
        severity="severity",
        note="note",
        estimated_cents="estimated_cents",
    ),
    ("survey", "finalize"): route(surveys.finalize_survey, "@actor", "id"),
    ("survey", "summary"): route(surveys.survey_summary, "id"),
    ("survey", "report"): route(surveys.surveys_report),
    ("cinema", "add-room"): route(
        cinema.add_room,
        "@actor",
        code="code",
        name="name",
        capacity="capacity",
        ticket_cents="ticket_cents",
        format="format",
        accessible_seats="accessible_seats",
    ),
    ("cinema", "rooms"): route(cinema.list_rooms, status="status", format="format", limit="limit"),
    ("cinema", "show-room"): route(cinema.get_room, "id"),
    ("cinema", "room-status"): route(cinema.set_room_status, "@actor", "id", "status"),
    ("cinema", "reprice"): route(cinema.reprice_room, "@actor", "id", ticket_cents="ticket_cents"),
    ("cinema", "schedule"): route(
        cinema.schedule_screening,
        "@actor",
        room_id="room",
        film_title="film",
        starts_at="starts",
        runtime_minutes="runtime_minutes",
    ),
    ("cinema", "screenings"): route(
        cinema.list_screenings, room_id="room", status="status", limit="limit"
    ),
    ("cinema", "show-screening"): route(cinema.get_screening, "id"),
    ("cinema", "book"): route(
        cinema.book_seats,
        "@actor",
        screening_id="screening",
        guest_name="guest",
        seats="seats",
        accessible_seats="accessible_seats",
        customer_id="customer",
    ),
    ("cinema", "bookings"): route(
        cinema.list_bookings,
        screening_id="screening",
        customer_id="customer",
        status="status",
        limit="limit",
    ),
    ("cinema", "show-booking"): route(cinema.get_booking, "id"),
    ("cinema", "admit"): route(cinema.admit_booking, "@actor", "id"),
    ("cinema", "cancel-booking"): route(cinema.cancel_booking, "@actor", "id"),
    ("cinema", "start"): route(cinema.start_screening, "@actor", "id"),
    ("cinema", "complete"): route(cinema.complete_screening, "@actor", "id"),
    ("cinema", "cancel-screening"): route(cinema.cancel_screening, "@actor", "id"),
    ("cinema", "invoice"): route(cinema_reports.invoice_booking, "@actor", "id", due_date="due"),
    ("cinema", "report"): route(cinema_reports.cinema_report),
}


def dispatch_site(conn: sqlite3.Connection, actor: str, args: argparse.Namespace) -> object:
    command = args.command
    action = args.action
    routed, payload = dispatch_route(_ROUTES, conn, actor, args)
    if routed:
        return payload

    if command == "charter" and action in ("complete", "cancel"):
        target = "completed" if action == "complete" else "cancelled"
        return charters.transition_booking(conn, actor, args.id, target)

    if command == "storm" and action in ("warning", "passed", "cancel"):
        target = "cancelled" if action == "cancel" else action
        return storm.transition_event(conn, actor, args.id, target)

    if command == "membership" and action == "discount":
        return {
            "customer_id": args.customer_id,
            "amount_cents": args.amount_cents,
            "discount_cents": memberships.member_discount(
                conn, args.customer_id, args.amount_cents, date.today()
            ),
        }

    if command == "bank" and action == "add-line":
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

    if command == "incident":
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
        if action == "overdue":
            now = datetime.now(timezone.utc).replace(tzinfo=None)
            return incidents.overdue_critical(conn, now)

    if command == "actor" and action == "strict":
        return actors.set_strict_mode(conn, actor, args.state == "on")

    if command == "survey" and action == "latest":
        result = surveys.latest_survey(conn, args.vessel_id)
        return result if result is not None else {"latest": None}

    raise ValidationError("unknown_command", f"unknown command: {command} {action}")
