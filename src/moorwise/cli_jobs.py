"""Workshop and harbour jobs: engines, rigging, trades, and salvage."""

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


def add_jobs_commands(
    commands: argparse._SubParsersAction,  # type: ignore[type-arg]
) -> None:
    engine = actions(subcommand(commands, "engine", "engine service"))
    schedule_engine = engine.add_parser("schedule-job", help="schedule")
    required_int(schedule_engine, "--vessel", "--customer")
    required(schedule_engine, "--kind", "--date")
    required_int(schedule_engine, "--hours", "--labour-cents", "--parts-cents")
    list_action(engine, "list", "list jobs")
    id_leaf(engine, "show", "show one job")
    id_leaf(engine, "complete", "complete")
    invoice_engine = id_leaf(engine, "invoice", "invoice")
    required(invoice_engine, "--due")
    engine.add_parser("overdue", help="overdue jobs")
    engine.add_parser("report", help="report")

    engine.add_parser("due", help="service due report")

    rigging = actions(subcommand(commands, "rigging", "rigging"))
    schedule_rigging = rigging.add_parser("schedule-job", help="schedule")
    required_int(schedule_rigging, "--vessel", "--customer")
    required(schedule_rigging, "--kind", "--date")
    required_int(schedule_rigging, "--price-cents")
    list_action(rigging, "list", "list jobs")
    id_leaf(rigging, "show", "show one job")
    id_leaf(rigging, "complete", "complete")
    invoice_rigging = id_leaf(rigging, "invoice", "invoice")
    required(invoice_rigging, "--due")
    rigging.add_parser("overdue", help="overdue jobs")
    rigging.add_parser("report", help="report")

    add_rigging_item = rigging.add_parser("add-item", help="add item")
    required_int(add_rigging_item, "--job")
    required(add_rigging_item, "--description")
    required_int(add_rigging_item, "--quantity", "--unit-cents")
    rigging_items = list_action(rigging, "items", "list items")
    id_argument(rigging_items)

    electronics = actions(subcommand(commands, "electronics", "marine electronics"))
    schedule_electronics = electronics.add_parser("schedule-job", help="schedule")
    required_int(schedule_electronics, "--vessel", "--customer")
    required(schedule_electronics, "--device", "--kind", "--date")
    required_int(schedule_electronics, "--price-cents")
    list_action(electronics, "list", "list jobs")
    id_leaf(electronics, "show", "show one job")
    id_leaf(electronics, "complete", "complete")
    invoice_electronics = id_leaf(electronics, "invoice", "invoice")
    required(invoice_electronics, "--due")
    electronics.add_parser("overdue", help="overdue jobs")
    electronics.add_parser("report", help="report")

    id_leaf(electronics, "warranty", "warranty check")

    valeting = actions(subcommand(commands, "valeting", "boat valeting"))
    package_add = valeting.add_parser("package-add", help="add package")
    required(package_add, "--code", "--name")
    required_int(package_add, "--price-cents", "--hours-x10")
    list_action(valeting, "packages", "list packages")
    book_valeting = valeting.add_parser("book", help="book valeting")
    required_int(book_valeting, "--package", "--vessel", "--customer")
    required(book_valeting, "--date")
    list_action(valeting, "list", "list jobs")
    id_leaf(valeting, "show", "show one job")
    id_leaf(valeting, "complete", "complete")
    invoice_valeting = id_leaf(valeting, "invoice", "invoice")
    required(invoice_valeting, "--due")
    valeting.add_parser("overdue", help="overdue jobs")
    valeting.add_parser("report", help="report")

    pilotage = actions(subcommand(commands, "pilotage", "pilotage"))
    book_pilot = pilotage.add_parser("book", help="book a pilot")
    required_int(book_pilot, "--vessel", "--customer")
    required(book_pilot, "--pilot")
    book_pilot.add_argument("--from", dest="from_location", required=True)
    book_pilot.add_argument("--to", dest="to_location", required=True)
    required(book_pilot, "--at")
    required_int(book_pilot, "--fee-cents")
    list_action(pilotage, "list", "list pilot jobs")
    id_leaf(pilotage, "show", "show one job")
    id_leaf(pilotage, "complete", "complete")
    invoice_pilot = id_leaf(pilotage, "invoice", "invoice")
    required(invoice_pilot, "--due")
    pilotage.add_parser("report", help="pilotage report")

    towage = actions(subcommand(commands, "towage", "towage"))
    book_tow = towage.add_parser("book", help="book a tow")
    required_int(book_tow, "--vessel", "--customer")
    required(book_tow, "--tug", "--origin", "--destination")
    required_int(book_tow, "--distance-km")
    required(book_tow, "--date")
    required_int(book_tow, "--rate-cents")
    list_action(towage, "list", "list tow jobs")
    id_leaf(towage, "show", "show one job")
    id_leaf(towage, "start", "start tow")
    id_leaf(towage, "deliver", "deliver")
    invoice_tow = id_leaf(towage, "invoice", "invoice")
    required(invoice_tow, "--due")
    towage.add_parser("overdue", help="overdue tows")
    towage.add_parser("report", help="towage report")

    dues = actions(subcommand(commands, "harbour-dues", "harbour dues"))
    rate_set = dues.add_parser("rate-set", help="set a rate")
    rate_set.add_argument("--class", dest="vessel_class", required=True)
    required_int(rate_set, "--cents")
    list_action(dues, "rates", "list rates")
    open_charge = dues.add_parser("open-charge", help="open a charge")
    required_int(open_charge, "--vessel", "--customer")
    open_charge.add_argument("--class", dest="vessel_class", required=True)
    required_int(open_charge, "--gt")
    required(open_charge, "--arrived")
    list_action(dues, "list", "list charges")
    id_leaf(dues, "show", "show one charge")
    close_charge = id_leaf(dues, "close-charge", "close")
    required(close_charge, "--departed")
    invoice_charge = id_leaf(dues, "invoice", "invoice")
    required(invoice_charge, "--due")
    dues.add_parser("open-charges", help="open charges")
    dues.add_parser("report", help="dues report")

    salvage = actions(subcommand(commands, "salvage", "salvage cases"))
    open_case = salvage.add_parser("open-case", help="open a case")
    required_int(open_case, "--vessel", "--customer")
    required(open_case, "--date", "--description")
    required_int(open_case, "--value-cents", "--award-bp")
    list_action(salvage, "list", "list cases")
    id_leaf(salvage, "show", "show one case")
    id_leaf(salvage, "award", "case award")
    settle = id_leaf(salvage, "settle", "settle a case")
    settle.add_argument("--settled-cents", type=int, default=None)
    invoice_case = id_leaf(salvage, "invoice", "invoice")
    required(invoice_case, "--due")
    salvage.add_parser("report", help="salvage report")

    antifouling = actions(subcommand(commands, "antifouling", "antifouling jobs"))
    schedule_antifouling = antifouling.add_parser("schedule-job", help="schedule")
    required_int(schedule_antifouling, "--vessel", "--customer")
    required(schedule_antifouling, "--date")
    required_int(schedule_antifouling, "--coats", "--paint-x10", "--price-cents")
    list_action(antifouling, "list", "list jobs")
    id_leaf(antifouling, "show", "show one job")
    id_leaf(antifouling, "complete", "complete")
    invoice_antifouling = id_leaf(antifouling, "invoice", "invoice")
    required(invoice_antifouling, "--due")
    antifouling.add_parser("overdue", help="overdue jobs")
    antifouling.add_parser("report", help="report")

    carpentry = actions(subcommand(commands, "carpentry", "carpentry jobs"))
    schedule_carpentry = carpentry.add_parser("schedule-job", help="schedule")
    required_int(schedule_carpentry, "--vessel", "--customer")
    required(schedule_carpentry, "--description", "--date")
    required_int(schedule_carpentry, "--labour-cents")
    optional_int(schedule_carpentry, "--materials-cents")
    list_action(carpentry, "list", "list jobs")
    id_leaf(carpentry, "show", "show one job")
    id_leaf(carpentry, "complete", "complete")
    invoice_carpentry = id_leaf(carpentry, "invoice", "invoice")
    required(invoice_carpentry, "--due")
    carpentry.add_parser("overdue", help="overdue jobs")
    carpentry.add_parser("report", help="report")

    plumbing = actions(subcommand(commands, "plumbing", "plumbing jobs"))
    schedule_plumbing = plumbing.add_parser("schedule-job", help="schedule")
    required_int(schedule_plumbing, "--vessel", "--customer")
    required(schedule_plumbing, "--kind", "--date")
    required_int(schedule_plumbing, "--price-cents")
    flag(schedule_plumbing, "--urgent")
    list_action(plumbing, "list", "list jobs")
    id_leaf(plumbing, "show", "show one job")
    id_leaf(plumbing, "complete", "complete")
    invoice_plumbing = id_leaf(plumbing, "invoice", "invoice")
    required(invoice_plumbing, "--due")
    plumbing.add_parser("overdue", help="overdue jobs")
    plumbing.add_parser("report", help="report")

    upholstery = actions(subcommand(commands, "upholstery", "upholstery"))
    receive_upholstery = upholstery.add_parser("receive", help="receive")
    required_int(receive_upholstery, "--customer")
    optional_int(receive_upholstery, "--vessel")
    required(receive_upholstery, "--item", "--fabric", "--date")
    required_int(receive_upholstery, "--quote-cents")
    list_action(upholstery, "list", "list jobs")
    id_leaf(upholstery, "show", "show one job")
    id_leaf(upholstery, "start", "start")
    ready_upholstery = id_leaf(upholstery, "ready", "ready")
    required_int(ready_upholstery, "--final-cents")
    id_leaf(upholstery, "collect", "collect")
    invoice_upholstery = id_leaf(upholstery, "invoice", "invoice")
    required(invoice_upholstery, "--due")
    upholstery.add_parser("report", help="report")

    crane = actions(subcommand(commands, "crane", "harbour crane lifts"))
    add_crane = crane.add_parser("add", help="add a crane")
    required(add_crane, "--code", "--name")
    required_int(add_crane, "--capacity-tonnes", "--base-fee-cents", "--per-tonne-cents")
    list_action(crane, "list", "list cranes")
    id_leaf(crane, "show", "show one crane")
    crane_status = id_leaf(crane, "status", "set crane status")
    required_choice(crane_status, "--status", ["available", "maintenance", "retired"])
    book_crane = crane.add_parser("book", help="book a lift")
    required_int(book_crane, "--crane", "--vessel", "--customer")
    required_int(book_crane, "--weight-kg")
    required(book_crane, "--at")
    required_int(book_crane, "--duration-minutes")
    list_action(crane, "lifts", "list lifts")
    id_leaf(crane, "show-lift", "show one lift")
    id_leaf(crane, "quote", "lift quote")
    id_leaf(crane, "start", "start lift")
    id_leaf(crane, "complete", "complete lift")
    id_leaf(crane, "cancel", "cancel lift")
    invoice_crane = id_leaf(crane, "invoice", "invoice")
    required(invoice_crane, "--due")
    crane.add_parser("overdue", help="overdue lifts")
    crane.add_parser("report", help="crane report")

    helipad = actions(subcommand(commands, "helipad", "marina helipad bookings"))
    add_pad = helipad.add_parser("add", help="add a helipad")
    required(add_pad, "--code", "--name")
    required_int(add_pad, "--max-weight-kg", "--landing-cents", "--hourly-cents")
    required_int(add_pad, "--max-wind-knots", "--max-gust-knots", "--min-visibility-m")
    list_action(helipad, "list", "list helipads")
    id_leaf(helipad, "show", "show one helipad")
    pad_status = id_leaf(helipad, "status", "set helipad status")
    required_choice(pad_status, "--status", ["available", "maintenance", "closed"])
    book_pad = helipad.add_parser("book", help="book a helipad slot")
    required_int(book_pad, "--pad", "--customer")
    required(book_pad, "--registration")
    required_int(book_pad, "--weight-kg", "--passengers")
    required(book_pad, "--at")
    required_int(book_pad, "--duration-minutes")
    list_action(helipad, "bookings", "list helipad bookings")
    id_leaf(helipad, "show-booking", "show one helipad booking")
    id_leaf(helipad, "quote", "helipad booking quote")
    weather_pad = id_leaf(helipad, "weather-check", "check landing weather")
    required_int(weather_pad, "--wind-knots", "--gust-knots", "--visibility-m")
    land_pad = id_leaf(helipad, "land", "land a booked aircraft")
    required_int(land_pad, "--wind-knots", "--gust-knots", "--visibility-m")
    optional(land_pad, "--at")
    depart_pad = id_leaf(helipad, "depart", "depart a landed aircraft")
    optional(depart_pad, "--at")
    id_leaf(helipad, "cancel", "cancel a helipad booking")
    invoice_pad = id_leaf(helipad, "invoice", "invoice a helipad booking")
    required(invoice_pad, "--due")
    helipad.add_parser("overdue", help="overdue helipad bookings")
    helipad.add_parser("report", help="helipad report")

    outboard = actions(subcommand(commands, "outboard", "outboard motor servicing"))
    add_motor = outboard.add_parser("add-motor", help="register an outboard motor")
    required_int(add_motor, "--customer")
    required(add_motor, "--serial", "--make", "--model")
    required_int(add_motor, "--year", "--horsepower-x10", "--shaft-cm")
    required_choice(
        add_motor,
        "--fuel",
        ["petrol_two_stroke", "petrol_four_stroke", "diesel", "electric"],
    )
    list_action(outboard, "motors", "list outboard motors")
    id_leaf(outboard, "show-motor", "show one outboard motor")
    motor_status = id_leaf(outboard, "motor-status", "set outboard motor status")
    required_choice(motor_status, "--status", ["active", "retired"])
    schedule_outboard = outboard.add_parser("schedule-job", help="schedule a service job")
    required_int(schedule_outboard, "--motor", "--customer")
    required_choice(
        schedule_outboard,
        "--kind",
        [
            "annual_service",
            "diagnostic",
            "impeller",
            "gear_oil",
            "spark_plugs",
            "winterisation",
            "repair",
        ],
    )
    required(schedule_outboard, "--date", "--promised")
    required_int(
        schedule_outboard,
        "--hours",
        "--labour-cents",
        "--parts-cents",
        "--consumables-cents",
        "--disposal-cents",
    )
    list_action(outboard, "list", "list outboard jobs")
    id_leaf(outboard, "show", "show one outboard job")
    for leaf, help_text in (
        ("receive", "receive a motor on the bench"),
        ("start", "start an outboard job"),
        ("ready", "mark an outboard job ready"),
        ("collect", "collect a ready motor"),
    ):
        dated = id_leaf(outboard, leaf, help_text)
        optional(dated, "--date")
    id_leaf(outboard, "cancel", "cancel an outboard job")
    invoice_outboard = id_leaf(outboard, "invoice", "invoice an outboard job")
    required(invoice_outboard, "--due")
    outboard.add_parser("overdue", help="overdue outboard jobs")
    outboard.add_parser("due", help="service due report")
    outboard.add_parser("report", help="outboard report")

    pressure = actions(subcommand(commands, "pressure-wash", "pressure washing"))
    add_unit = pressure.add_parser("add-unit", help="add a pressure washing unit")
    required(add_unit, "--code", "--name")
    required_int(
        add_unit,
        "--max-pressure-bar",
        "--flow-litres-per-minute",
        "--setup-cents",
        "--detergent-cents-per-litre",
    )
    list_action(pressure, "units", "list pressure washing units")
    id_leaf(pressure, "show-unit", "show one pressure washing unit")
    unit_status = id_leaf(pressure, "unit-status", "set unit status")
    required_choice(unit_status, "--status", ["available", "maintenance", "retired"])
    reprice = id_leaf(pressure, "reprice", "reprice a unit")
    required_int(reprice, "--setup-cents", "--detergent-cents-per-litre")
    quote = pressure.add_parser("quote", help="quote a pressure washing job")
    required_int(quote, "--unit", "--area-m2-x10", "--pressure-bar")
    required_choice(quote, "--surface", ["hull", "deck", "pontoon", "canopy"])
    optional_int(quote, "--detergent-litres-x10")
    book_pressure = pressure.add_parser("book", help="book a pressure washing job")
    required_int(
        book_pressure,
        "--unit",
        "--vessel",
        "--customer",
        "--area-m2-x10",
        "--pressure-bar",
        "--detergent-litres-x10",
    )
    required_choice(book_pressure, "--surface", ["hull", "deck", "pontoon", "canopy"])
    required(book_pressure, "--starts", "--ends")
    list_action(pressure, "list", "list pressure washing jobs")
    id_leaf(pressure, "show", "show one pressure washing job")
    id_leaf(pressure, "start", "start a pressure washing job")
    complete_pressure = id_leaf(pressure, "complete", "complete a pressure washing job")
    required_int(complete_pressure, "--water-litres", "--detergent-used-litres-x10")
    id_leaf(pressure, "cancel", "cancel a pressure washing job")
    invoice_pressure = id_leaf(pressure, "invoice", "invoice a pressure washing job")
    required(invoice_pressure, "--due")
    pressure.add_parser("overdue", help="overdue pressure washing jobs")
    pressure.add_parser("report", help="pressure washing report")

    solar = actions(subcommand(commands, "solar-clean", "solar panel cleaning"))
    add_array = solar.add_parser("add-array", help="add a solar array")
    required(add_array, "--code", "--name", "--location")
    required_int(add_array, "--customer")
    optional_int(add_array, "--vessel")
    required_choice(add_array, "--mounting", ["vessel", "roof", "canopy", "ground"])
    required_int(
        add_array,
        "--panel-count",
        "--capacity-watts",
        "--tilt-degrees",
        "--clean-cents-per-panel",
        "--setup-cents",
    )
    list_action(solar, "arrays", "list solar arrays")
    id_leaf(solar, "show-array", "show one solar array")
    array_status = id_leaf(solar, "array-status", "set array status")
    required_choice(array_status, "--status", ["available", "maintenance", "retired"])
    reprice_solar = id_leaf(solar, "reprice", "reprice an array")
    required_int(reprice_solar, "--clean-cents-per-panel", "--setup-cents")
    quote_solar = solar.add_parser("quote", help="quote a solar cleaning job")
    required_int(quote_solar, "--array", "--panels")
    required_choice(quote_solar, "--method", ["dry", "wet", "deionised"])
    book_solar = solar.add_parser("book", help="book a solar cleaning job")
    required_int(book_solar, "--array", "--customer", "--panels")
    required_choice(book_solar, "--method", ["dry", "wet", "deionised"])
    required(book_solar, "--starts", "--ends")
    list_action(solar, "list", "list solar cleaning jobs")
    id_leaf(solar, "show", "show one solar cleaning job")
    id_leaf(solar, "start", "start a solar cleaning job")
    complete_solar = id_leaf(solar, "complete", "complete a solar cleaning job")
    required_int(
        complete_solar,
        "--panels-cleaned",
        "--water-litres",
        "--output-before-watts",
        "--output-after-watts",
    )
    id_leaf(solar, "cancel", "cancel a solar cleaning job")
    invoice_solar = id_leaf(solar, "invoice", "invoice a solar cleaning job")
    required(invoice_solar, "--due")
    solar.add_parser("overdue", help="overdue solar cleaning jobs")
    solar.add_parser("report", help="solar cleaning report")

    hot_tub = actions(subcommand(commands, "hot-tub", "hot tub bookings"))
    add_tub = hot_tub.add_parser("add-tub", help="add a hot tub")
    required(add_tub, "--code", "--name")
    choice(add_tub, "--kind", ["cedar", "acrylic", "inflatable"], default="acrylic")
    required_int(add_tub, "--capacity", "--volume-litres", "--hourly-cents", "--deposit-cents")
    optional_int(add_tub, "--jet-seats", "--jets", "--towel-cents", default=0)
    optional_int(add_tub, "--max-temperature-c", default=38)
    choice(add_tub, "--cover", ["hard", "soft", "none"], default="hard")
    tubs = list_action(hot_tub, "tubs", "list hot tubs")
    optional(tubs, "--status", "--kind")
    id_leaf(hot_tub, "show-tub", "show one hot tub")
    status_leaf(hot_tub, "tub-status", "set hot tub status")
    book_tub = hot_tub.add_parser("book", help="book a hot tub")
    required_int(book_tub, "--tub", "--customer", "--guests", "--youngest-age")
    required(book_tub, "--starts", "--ends")
    optional_int(book_tub, "--jets-used", "--towels", default=0)
    optional_int(book_tub, "--temperature-c", default=38)
    booking_leaves(hot_tub, "hot tub")

    recording = actions(subcommand(commands, "recording", "recording studios"))
    add_recording_studio = recording.add_parser("add-studio", help="add a recording studio")
    required(add_recording_studio, "--code", "--name")
    choice(
        add_recording_studio, "--kind", ["live", "vocal", "podcast", "production"], default="live"
    )
    required_int(add_recording_studio, "--capacity", "--input-channels")
    required_int(add_recording_studio, "--hourly-cents", "--deposit-cents")
    optional_int(add_recording_studio, "--headphone-mixes", "--isolation-booths", default=0)
    optional_int(add_recording_studio, "--engineer-hourly-cents", "--mix-cents", default=0)
    recording_studios = list_action(recording, "studios", "list recording studios")
    optional(recording_studios, "--status", "--kind")
    id_leaf(recording, "show-studio", "show one recording studio")
    status_leaf(recording, "studio-status", "set recording studio status")
    book_recording = recording.add_parser("book", help="book a recording studio")
    required_int(book_recording, "--studio", "--customer", "--musicians")
    required(book_recording, "--starts", "--ends")
    choice(
        book_recording,
        "--purpose",
        ["tracking", "overdub", "mixing", "mastering", "podcast"],
        default="tracking",
    )
    optional_int(book_recording, "--channels-used", default=1)
    optional_int(book_recording, "--mixes-used", "--booths-used", "--tracks", default=0)
    flag(book_recording, "--engineer")
    booking_leaves(recording, "recording")

    dance = actions(subcommand(commands, "dance", "dance studios"))
    add_dance_studio = dance.add_parser("add-studio", help="add a dance studio")
    required(add_dance_studio, "--code", "--name")
    choice(
        add_dance_studio,
        "--kind",
        ["ballet", "ballroom", "contemporary", "street"],
        default="ballet",
    )
    choice(add_dance_studio, "--floor", ["sprung", "marley", "parquet"], default="sprung")
    required_int(add_dance_studio, "--capacity", "--hourly-cents", "--deposit-cents")
    optional_int(add_dance_studio, "--barre-places", "--mirrors", "--shoe-cents", default=0)
    dance_studios = list_action(dance, "studios", "list dance studios")
    optional(dance_studios, "--status", "--kind")
    id_leaf(dance, "show-studio", "show one dance studio")
    status_leaf(dance, "studio-status", "set dance studio status")
    book_dance = dance.add_parser("book", help="book a dance studio")
    required_int(book_dance, "--studio", "--customer", "--dancers")
    required(book_dance, "--starts", "--ends")
    choice(
        book_dance,
        "--style",
        ["ballet", "ballroom", "contemporary", "street", "pointe"],
        default="ballet",
    )
    choice(
        book_dance,
        "--level",
        ["beginner", "intermediate", "advanced", "all-levels"],
        default="all-levels",
    )
    optional(book_dance, "--instructor")
    optional_int(book_dance, "--barre-used", "--shoes-used", default=0)
    booking_leaves(dance, "dance")
