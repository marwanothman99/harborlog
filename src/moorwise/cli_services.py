"""Customer services: charters, memberships, visitors, and compliance."""

from __future__ import annotations

import argparse

from moorwise.cli_common import (
    actions,
    booking_leaves,
    choice,
    flag,
    id_argument,
    id_leaf,
    list_action,
    optional,
    optional_int,
    required,
    required_choice,
    required_int,
    status_leaf,
    subcommand,
)


def add_services_commands(
    commands: argparse._SubParsersAction,  # type: ignore[type-arg]
) -> None:
    charter = actions(subcommand(commands, "charter", "charter fleet"))
    add_boat = charter.add_parser("boat-add", help="add a charter boat")
    required_int(add_boat, "--vessel-id", "--hourly-cents", "--max-guests")
    flag(add_boat, "--captain-required")
    list_action(charter, "boats", "list charter boats")
    status_leaf(charter, "boat-status", "set boat status", ["available", "maintenance", "retired"])
    book_charter = charter.add_parser("book", help="book a charter")
    required_int(book_charter, "--boat-id", "--customer-id")
    required(book_charter, "--starts", "--ends")
    required_int(book_charter, "--guests")
    optional(book_charter, "--captain")
    list_action(charter, "bookings", "list charter bookings")
    for name in ("complete", "cancel"):
        item = charter.add_parser(name, help=f"{name} a charter")
        id_argument(item)
    bill_charter = id_leaf(charter, "invoice", "invoice a charter")
    required(bill_charter, "--due")
    charter.add_parser("report", help="charter report")

    sublet = actions(subcommand(commands, "sublet", "slip subletting"))
    request = sublet.add_parser("request", help="request a sublet")
    required_int(request, "--contract-id", "--subtenant-id", "--vessel-id")
    required(request, "--starts", "--ends")
    required_int(request, "--monthly-cents")
    optional_int(request, "--marina-fee-basis-points", default=1000)
    list_action(sublet, "list", "list sublets")
    id_leaf(sublet, "show", "show one sublet")
    for name in ("approve", "reject", "activate", "end", "cancel"):
        item = sublet.add_parser(name, help=f"{name} a sublet")
        id_argument(item)
    bill_sublet = id_leaf(sublet, "invoice", "invoice sublet months")
    required_int(bill_sublet, "--months")
    required(bill_sublet, "--due")
    sublet.add_parser("report", help="sublet report")

    storm = actions(subcommand(commands, "storm", "storm preparation"))
    add_storm = storm.add_parser("event", help="create a storm event")
    required(add_storm, "--name", "--landfall")
    required_int(add_storm, "--category")
    list_action(storm, "events", "list storm events")
    for name in ("warning", "passed", "cancel"):
        item = storm.add_parser(name, help=f"mark event {name}")
        id_argument(item)
    generate = storm.add_parser("generate", help="generate vessel actions")
    required_int(generate, "--event-id")
    list_action(storm, "actions", "list storm actions")
    for name in ("done", "skip"):
        item = storm.add_parser(name, help=f"mark action {name}")
        id_argument(item)
    readiness = storm.add_parser("readiness", help="storm readiness")
    required_int(readiness, "--event-id")
    storm.add_parser("report", help="storm report")

    membership = actions(subcommand(commands, "membership", "club memberships"))
    add_tier = membership.add_parser("tier-add", help="add a tier")
    required(add_tier, "--code", "--name")
    required_int(add_tier, "--annual-cents")
    optional_int(add_tier, "--discount-basis-points", "--guest-passes")
    list_action(membership, "tiers", "list tiers")
    join = membership.add_parser("join", help="join a membership")
    required_int(join, "--customer-id", "--tier-id")
    required(join, "--starts")
    list_action(membership, "list", "list memberships")
    for name in ("renew", "cancel", "guest-pass"):
        item = membership.add_parser(name, help=f"{name} a membership")
        id_argument(item)
    membership.add_parser("expire", help="expire ended memberships")
    discount = membership.add_parser("discount", help="member discount")
    required_int(discount, "--customer-id", "--amount-cents")
    membership.add_parser("report", help="membership report")

    bank = actions(subcommand(commands, "bank", "bank reconciliation"))
    add_line = bank.add_parser("add-line", help="add a statement line")
    required(add_line, "--date", "--description")
    required_int(add_line, "--amount-cents")
    optional(add_line, "--reference")
    list_action(bank, "lines", "list statement lines")
    bank.add_parser("auto-match", help="match lines to payments")
    match = id_leaf(bank, "match", "match one line manually")
    required_int(match, "--payment-id")
    id_leaf(bank, "ignore", "ignore a line")
    bank.add_parser("report", help="reconciliation report")

    incident = actions(subcommand(commands, "incident", "security incidents"))
    report_incident = incident.add_parser("report-new", help="report an incident")
    required_choice(
        report_incident, "--kind", ["theft", "damage", "safety", "pollution", "trespass", "other"]
    )
    required_choice(report_incident, "--severity", ["low", "medium", "high", "critical"])
    required(report_incident, "--title")
    optional_int(report_incident, "--berth-id", "--vessel-id")
    list_action(incident, "list", "list incidents")
    id_leaf(incident, "show", "show one incident")
    note = id_leaf(incident, "note", "add a note")
    required(note, "--text")
    for name in ("investigate", "close"):
        item = incident.add_parser(name, help=f"{name} an incident")
        id_argument(item)
    resolve = id_leaf(incident, "resolve", "resolve an incident")
    required(resolve, "--resolution")
    incident.add_parser("open", help="open incidents by severity")
    incident.add_parser("overdue", help="overdue critical incidents")
    incident.add_parser("report", help="incident report")

    tender = actions(subcommand(commands, "tender", "tender dock"))
    add_spot = tender.add_parser("spot-add", help="add a tender spot")
    required(add_spot, "--code")
    required_int(add_spot, "--max-length-cm", "--monthly-cents")
    list_action(tender, "spots", "list tender spots")
    status_leaf(tender, "spot-status", "set spot status")
    assign_tender = tender.add_parser("assign", help="assign a tender")
    required_int(assign_tender, "--spot-id", "--customer-id")
    required(assign_tender, "--name")
    required_int(assign_tender, "--length-cm")
    required(assign_tender, "--starts", "--ends")
    list_action(tender, "assignments", "list assignments")
    for name in ("end", "cancel"):
        item = tender.add_parser(name, help=f"{name} an assignment")
        id_argument(item)
    bill_tender = id_leaf(tender, "invoice", "invoice assignment months")
    required_int(bill_tender, "--months")
    required(bill_tender, "--due")
    tender.add_parser("report", help="tender report")

    visitor = actions(subcommand(commands, "visitor", "visiting vessels"))
    register = visitor.add_parser("register", help="register a visitor")
    required(register, "--vessel-name", "--registration", "--owner-name")
    required_int(register, "--length-cm", "--beam-cm", "--draft-cm")
    required(register, "--arrived")
    required_int(register, "--nightly-cents")
    list_action(visitor, "list", "list visitors")
    id_leaf(visitor, "show", "show one visitor")
    assign_berth = id_leaf(visitor, "assign", "assign a berth")
    required_int(assign_berth, "--berth-id")
    required(assign_berth, "--departs")
    id_leaf(visitor, "arrive", "mark arrived")
    depart = id_leaf(visitor, "depart", "mark departed")
    required(depart, "--date")
    id_leaf(visitor, "cancel", "cancel a visitor")
    bill_visitor = id_leaf(visitor, "invoice", "invoice a visitor")
    required_int(bill_visitor, "--customer-id")
    required(bill_visitor, "--due")
    visitor.add_parser("report", help="visitor report")

    actor = actions(subcommand(commands, "actor", "actor registry and roles"))
    register_actor = actor.add_parser("register", help="register an actor")
    required(register_actor, "--name")
    required_choice(register_actor, "--role", ["admin", "operator", "viewer"])
    list_action(actor, "list", "list actors")
    show_actor = actor.add_parser("show", help="show one actor")
    required(show_actor, "--name")
    role = actor.add_parser("role", help="set an actor role")
    required(role, "--name")
    choice(role, "role", ["admin", "operator", "viewer"])
    for name in ("deactivate", "reactivate"):
        item = actor.add_parser(name, help=f"{name} an actor")
        required(item, "--name")
    set_token = actor.add_parser("set-token", help="set or rotate an actor token")
    required(set_token, "--name")
    set_token.add_argument(
        "--token",
        required=True,
        help="new token, 16-256 characters (only its SHA-256 hash is stored)",
    )
    set_token.add_argument(
        "--expires-on",
        help="last date the token is valid, YYYY-MM-DD (omit for no expiry)",
    )
    clear_token = actor.add_parser("clear-token", help="remove an actor token")
    required(clear_token, "--name")
    strict = actor.add_parser("strict", help="toggle strict mode")
    choice(strict, "state", ["on", "off"])
    actor.add_parser("report", help="actor report")

    survey = actions(subcommand(commands, "survey", "condition surveys"))
    add_survey = survey.add_parser("add", help="create a survey")
    required_int(add_survey, "--vessel-id")
    required(add_survey, "--surveyor", "--date")
    required_int(add_survey, "--rating")
    list_action(survey, "list", "list surveys")
    id_leaf(survey, "show", "show one survey")
    finding = id_leaf(survey, "finding", "add a finding")
    required_choice(
        finding, "--area", ["hull", "rigging", "engine", "electrical", "safety", "interior"]
    )
    required_choice(finding, "--severity", ["ok", "minor", "major", "critical"])
    required(finding, "--note")
    optional_int(finding, "--estimated-cents")
    id_leaf(survey, "finalize", "finalize a survey")
    id_leaf(survey, "summary", "survey summary")
    latest = survey.add_parser("latest", help="latest final survey")
    required_int(latest, "--vessel-id")
    survey.add_parser("report", help="survey report")

    parking = actions(subcommand(commands, "parking", "parking permits"))
    add_zone = parking.add_parser("zone-add", help="add a parking zone")
    required(add_zone, "--code")
    required_int(add_zone, "--capacity", "--daily-cents")
    list_action(parking, "zones", "list parking zones")
    status_leaf(parking, "zone-status", "set zone status", ["open", "closed"])
    issue = parking.add_parser("issue", help="issue a permit")
    required_int(issue, "--zone-id", "--customer-id")
    required(issue, "--plate", "--starts", "--ends")
    list_action(parking, "permits", "list permits")
    id_leaf(parking, "show", "show one permit")
    for name in ("end", "cancel"):
        item = parking.add_parser(name, help=f"{name} a permit")
        id_argument(item)
    bill_permit = id_leaf(parking, "invoice", "invoice a permit")
    required(bill_permit, "--due")
    occupancy = parking.add_parser("occupancy", help="zone occupancy")
    required_int(occupancy, "--zone-id")
    required(occupancy, "--date")
    parking.add_parser("report", help="parking report")

    claim = actions(subcommand(commands, "claim", "insurance claims"))
    file_claim = claim.add_parser("file", help="file a claim")
    required_int(file_claim, "--vessel-id")
    required(file_claim, "--policy", "--incident-on", "--description")
    required_int(file_claim, "--claimed-cents")
    optional_int(file_claim, "--deductible-cents")
    optional(file_claim, "--filed-on")
    list_action(claim, "list", "list claims")
    id_leaf(claim, "show", "show one claim")
    id_leaf(claim, "review", "start review")
    approve = id_leaf(claim, "approve", "approve a claim")
    required_int(approve, "--approved-cents")
    deny = id_leaf(claim, "deny", "deny a claim")
    required(deny, "--reason")
    pay_claim = id_leaf(claim, "pay", "pay a claim")
    required_int(pay_claim, "--amount-cents")
    optional(pay_claim, "--paid-on")
    payments = list_action(claim, "payments", "list claim payments")
    id_argument(payments)
    id_leaf(claim, "close", "close a claim")
    claim.add_parser("report", help="claim report")

    comm = actions(subcommand(commands, "comm", "communications log"))
    log_comm = comm.add_parser("log", help="log a communication")
    required_int(log_comm, "--customer-id")
    required_choice(log_comm, "--channel", ["email", "sms", "phone", "in_person", "letter"])
    required_choice(log_comm, "--direction", ["inbound", "outbound"])
    required(log_comm, "--subject")
    optional(log_comm, "--follow-up")
    list_action(comm, "list", "list communications")
    id_leaf(comm, "show", "show one communication")
    id_leaf(comm, "done", "mark done")
    comm.add_parser("due", help="due follow-ups")
    preference = comm.add_parser("preference", help="show preference")
    required_int(preference, "--customer-id")
    set_preference = comm.add_parser("set-preference", help="set preference")
    required_int(set_preference, "--customer-id")
    required_choice(set_preference, "--channel", ["email", "sms", "phone", "in_person", "letter"])
    flag(set_preference, "--marketing-opt-in")
    comm.add_parser("report", help="communications report")

    quote = actions(subcommand(commands, "quote", "berth quotes"))
    create_quote = quote.add_parser("create", help="create a quote")
    required_int(create_quote, "--berth-id")
    optional_int(create_quote, "--customer-id")
    required_int(create_quote, "--vessel-length-cm")
    required(create_quote, "--starts", "--ends")
    list_action(quote, "list", "list quotes")
    id_leaf(quote, "show", "show one quote")
    id_leaf(quote, "accept", "accept a quote")
    quote.add_parser("expire", help="expire open quotes")
    convert = id_leaf(quote, "convert", "convert to reservation")
    required_int(convert, "--vessel-id")
    quote.add_parser("report", help="quote report")

    inspection = actions(subcommand(commands, "inspection", "safety inspections"))
    schedule = inspection.add_parser("schedule", help="schedule an inspection")
    required_choice(schedule, "--area", ["dock", "fuel", "yard", "electrical", "fire", "water"])
    required(schedule, "--inspector", "--date")
    required_int(schedule, "--interval-days")
    list_action(inspection, "list", "list inspections")
    id_leaf(inspection, "show", "show one inspection")
    item = id_leaf(inspection, "item", "record an item")
    required(item, "--name")
    required_choice(item, "--result", ["pass", "fail", "na"])
    optional(item, "--corrective-action", "--due")
    id_leaf(inspection, "complete", "complete an inspection")
    id_leaf(inspection, "resolve-item", "resolve an item")
    inspection.add_parser("overdue", help="overdue corrective actions")
    inspection.add_parser("due", help="due inspections")
    inspection.add_parser("report", help="inspection report")

    giftcard = actions(subcommand(commands, "giftcard", "gift cards"))
    issue_card = giftcard.add_parser("issue", help="issue a gift card")
    required_int(issue_card, "--amount-cents")
    required(issue_card, "--expires")
    optional(issue_card, "--code")
    optional_int(issue_card, "--customer-id")
    list_action(giftcard, "list", "list gift cards")
    id_leaf(giftcard, "show", "show one gift card")
    redeem_card = id_leaf(giftcard, "redeem", "redeem a gift card")
    required_int(redeem_card, "--invoice-id")
    optional_int(redeem_card, "--amount-cents")
    id_leaf(giftcard, "cancel", "cancel a gift card")
    giftcard.add_parser("expire", help="expire gift cards")
    redemptions = list_action(giftcard, "redemptions", "list redemptions")
    id_argument(redemptions)
    giftcard.add_parser("report", help="gift card report")

    loyalty = actions(subcommand(commands, "loyalty", "loyalty points"))
    earn = loyalty.add_parser("earn", help="earn points from an invoice")
    required_int(earn, "--customer-id", "--invoice-id")
    redeem_points = loyalty.add_parser("redeem", help="redeem points")
    required_int(redeem_points, "--customer-id", "--points")
    adjust = loyalty.add_parser("adjust", help="adjust points")
    required_int(adjust, "--customer-id", "--points")
    required(adjust, "--reference")
    account = loyalty.add_parser("account", help="show an account")
    required_int(account, "--customer-id")
    list_action(loyalty, "accounts", "list accounts")
    list_action(loyalty, "events", "list events")
    loyalty.add_parser("report", help="loyalty report")

    yoga = actions(subcommand(commands, "yoga", "yoga studios"))
    add_yoga_studio = yoga.add_parser("add-studio", help="add a yoga studio")
    required(add_yoga_studio, "--code", "--name")
    choice(add_yoga_studio, "--kind", ["indoor", "outdoor", "rooftop"], default="indoor")
    required_int(add_yoga_studio, "--capacity", "--mats", "--hourly-cents", "--deposit-cents")
    optional_int(add_yoga_studio, "--props", default=0)
    flag(add_yoga_studio, "--heated")
    optional_int(add_yoga_studio, "--temperature-c", default=21)
    optional_int(add_yoga_studio, "--mat-cents", default=0)
    yoga_studios = list_action(yoga, "studios", "list yoga studios")
    optional(yoga_studios, "--status", "--kind")
    id_leaf(yoga, "show-studio", "show one yoga studio")
    status_leaf(yoga, "studio-status", "set yoga studio status")
    book_yoga = yoga.add_parser("book", help="book a yoga studio")
    required_int(book_yoga, "--studio", "--customer", "--participants")
    required(book_yoga, "--starts", "--ends")
    choice(
        book_yoga,
        "--style",
        ["hatha", "vinyasa", "yin", "restorative", "hot", "prenatal"],
        default="hatha",
    )
    choice(
        book_yoga,
        "--level",
        ["beginner", "intermediate", "advanced", "all-levels"],
        default="all-levels",
    )
    optional(book_yoga, "--instructor")
    optional_int(book_yoga, "--mats-used", default=0)
    optional_int(book_yoga, "--props-used", default=0)
    booking_leaves(yoga, "yoga")

    pilates = actions(subcommand(commands, "pilates", "pilates studios"))
    add_pilates_studio = pilates.add_parser("add-studio", help="add a pilates studio")
    required(add_pilates_studio, "--code", "--name")
    choice(add_pilates_studio, "--kind", ["mat", "reformer", "mixed"], default="mat")
    required_int(add_pilates_studio, "--capacity", "--hourly-cents", "--deposit-cents")
    optional_int(add_pilates_studio, "--reformers", "--chairs", "--barrels", default=0)
    optional_int(add_pilates_studio, "--reformer-cents", default=0)
    pilates_studios = list_action(pilates, "studios", "list pilates studios")
    optional(pilates_studios, "--status", "--kind")
    id_leaf(pilates, "show-studio", "show one pilates studio")
    status_leaf(pilates, "studio-status", "set pilates studio status")
    book_pilates = pilates.add_parser("book", help="book a pilates studio")
    required_int(book_pilates, "--studio", "--customer", "--participants")
    required(book_pilates, "--starts", "--ends")
    choice(book_pilates, "--focus", ["mat", "reformer", "chair", "barrel"], default="mat")
    choice(
        book_pilates,
        "--level",
        ["beginner", "intermediate", "advanced", "all-levels"],
        default="all-levels",
    )
    optional(book_pilates, "--instructor")
    optional_int(book_pilates, "--reformers-used", "--chairs-used", "--barrels-used", default=0)
    booking_leaves(pilates, "pilates")

    battery = actions(subcommand(commands, "battery-locker", "battery charging lockers"))
    add_battery = battery.add_parser("add", help="add a battery charging locker")
    required(add_battery, "--code", "--location")
    required_choice(add_battery, "--connector", ["usb_c", "barrel", "xt60", "anderson", "mains"])
    required_int(
        add_battery,
        "--max-watts",
        "--max-battery-wh",
        "--session-cents",
        "--energy-cents-per-kwh",
        "--deposit-cents",
    )
    battery_list = list_action(battery, "list", "list battery charging lockers")
    optional(battery_list, "--status", "--connector")
    id_leaf(battery, "show", "show one battery charging locker")
    status_leaf(battery, "status", "set battery charging locker status")
    reprice_battery = id_leaf(battery, "reprice", "reprice a battery charging locker")
    required_int(reprice_battery, "--session-cents", "--energy-cents-per-kwh", "--deposit-cents")
    quote_battery = battery.add_parser("quote", help="quote a charging session")
    required_int(
        quote_battery, "--locker-id", "--battery-wh", "--start-percent", "--target-percent"
    )
    required_choice(quote_battery, "--connector", ["usb_c", "barrel", "xt60", "anderson", "mains"])
    book_battery = battery.add_parser("book", help="book a charging session")
    required_int(
        book_battery,
        "--locker-id",
        "--customer-id",
        "--battery-wh",
        "--start-percent",
        "--target-percent",
    )
    required(book_battery, "--battery-serial")
    required_choice(book_battery, "--connector", ["usb_c", "barrel", "xt60", "anderson", "mains"])
    book_battery.add_argument("--starts", required=True, help="YYYY-MM-DDTHH:MM")
    book_battery.add_argument("--ends", required=True, help="YYYY-MM-DDTHH:MM")
    battery_sessions = list_action(battery, "sessions", "list charging sessions")
    optional_int(battery_sessions, "--locker-id", "--customer-id", default=0)
    optional(battery_sessions, "--status")
    id_leaf(battery, "show-session", "show one charging session")
    for name in ("start", "cancel", "return-deposit", "forfeit-deposit"):
        item = battery.add_parser(name, help=f"{name} a charging session")
        id_argument(item)
    complete_battery = id_leaf(battery, "complete", "complete a charging session")
    required_int(complete_battery, "--actual-wh", "--final-percent")
    bill_battery = id_leaf(battery, "invoice", "invoice a completed charging session")
    required(bill_battery, "--due")
    reading_battery = battery.add_parser("record-reading", help="record a charge reading")
    required_int(reading_battery, "--session-id", "--percent", "--temperature-c-x10")
    optional_int(reading_battery, "--voltage-mv", default=0)
    reading_battery.add_argument("--at", required=True, help="YYYY-MM-DDTHH:MM")
    battery_readings = list_action(battery, "readings", "list charge readings")
    optional_int(battery_readings, "--session-id", default=0)
    flag(battery_readings, "--alerts-only")
    list_action(battery, "overdue", "list overdue charging sessions")
    battery.add_parser("report", help="battery locker counts, energy and alerts")

    weather = actions(subcommand(commands, "weather", "harbour weather"))
    record = weather.add_parser("record", help="record a reading")
    required(record, "--observed")
    required_int(
        record,
        "--wind-knots",
        "--gust-knots",
        "--direction-deg",
        "--pressure-x10",
        "--temperature-x10",
        "--visibility-m",
    )
    list_action(weather, "list", "list readings")
    daily = weather.add_parser("daily", help="daily summary")
    required(daily, "--date")
    gale = weather.add_parser("gale-days", help="gale days in a month")
    required(gale, "--month")
    weather.add_parser("report", help="weather report")
