"""Marina pet boarding kennels.

A kennel run is a coded enclosure for one pet at a time, sized and
rated by weight and species: a dog run never takes a cat and a cat
run never takes a dog, while a mixed run takes either. A booking
holds the run for a half-open date window ``[starts_on, ends_on)``
of whole nights, so a pet checking out on the morning another
checks in does not clash. The pet's vaccination must cover the
whole stay, expiry on or after the checkout date, and the declared
weight is refused whole over the run's rating, never clamped.

The nightly rate, deposit and per-walk price are snapshotted at
booking; booked walks are charged per day of the stay. The deposit
is held outside the invoice and settled explicitly once the pet
has checked out (or the booking was cancelled). While a pet is
checked in, staff record care events -- feeding, walks, medication,
vet visits -- so the stay carries its own evidence trail.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from moorwise import billing, storage_catalog, storage_common, store, validate
from moorwise.crew import parse_datetime
from moorwise.errors import StateError, ValidationError
from moorwise.kennel_reports import kennels_report, overdue_bookings
from moorwise.registry import get_customer

__all__ = ["kennels_report", "overdue_bookings"]

RUN_SPECIES = ("dog", "cat", "mixed")
PET_SPECIES = ("dog", "cat")
RUN_SIZES = ("small", "medium", "large")
RUN_STATUSES = ("available", "maintenance", "closed")
BOOKING_STATUSES = ("booked", "checked_in", "checked_out", "cancelled")
DEPOSIT_STATUSES = ("held", "returned", "forfeited")
CARE_KINDS = ("feeding", "walk", "medication", "vet")
MAX_NIGHTS = 60
MAX_WEIGHT_KG = 100
MAX_WALKS_PER_DAY = 4


def create_run(
    conn: sqlite3.Connection,
    actor: str,
    *,
    code: str,
    name: str,
    species: str,
    size: str,
    max_weight_kg: int,
    nightly_cents: int,
    deposit_cents: int,
    walk_cents: int = 0,
) -> dict[str, object]:
    clean_code = validate.require_code(code, "code")
    clean_name = validate.require_text(name, "name", max_length=80)
    clean_species = validate.require_choice(species, "species", RUN_SPECIES)
    clean_size = validate.require_choice(size, "size", RUN_SIZES)
    validate.require_int_range(
        max_weight_kg,
        1,
        MAX_WEIGHT_KG,
        "invalid_kennel_max_weight_kg",
        "max_weight_kg must be a whole number of kilograms",
        f"max_weight_kg must be between 1 and {MAX_WEIGHT_KG}",
    )
    validate.require_non_negative(nightly_cents, "nightly_cents")
    validate.require_non_negative(deposit_cents, "deposit_cents")
    validate.require_non_negative(walk_cents, "walk_cents")
    return storage_catalog.create_resource(
        conn,
        actor,
        storage_common.KENNELS,
        clean_code,
        "duplicate_kennel_code",
        (
            "code",
            "name",
            "species",
            "size",
            "max_weight_kg",
            "nightly_cents",
            "deposit_cents",
            "walk_cents",
        ),
        (
            clean_code,
            clean_name,
            clean_species,
            clean_size,
            max_weight_kg,
            nightly_cents,
            deposit_cents,
            walk_cents,
        ),
        get_run,
    )


def get_run(conn: sqlite3.Connection, run_id: int) -> dict[str, object]:
    return storage_catalog.get_resource(conn, storage_common.KENNELS, run_id)


def list_runs(
    conn: sqlite3.Connection,
    *,
    status: str = "",
    species: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(
        limit,
        (status, "status", RUN_STATUSES),
        (species, "species", RUN_SPECIES),
    )
    return storage_catalog.list_resources(
        conn,
        storage_common.KENNELS,
        limit,
        [("status", status, ""), ("species", species, "")],
    )


def set_run_status(
    conn: sqlite3.Connection,
    actor: str,
    run_id: int,
    status: str,
    today: date | None = None,
) -> dict[str, object]:
    return storage_catalog.set_resource_status(
        conn, actor, storage_common.KENNELS, run_id, status, get_run, today
    )


def _decorate(booking: dict[str, object]) -> dict[str, object]:
    start = validate.parse_date(str(booking["starts_on"]), "starts_on")
    end = validate.parse_date(str(booking["ends_on"]), "ends_on")
    nights = (end - start).days
    walks = store.as_int(booking["walks_per_day"]) * nights
    booking["nights"] = nights
    booking["walks"] = walks
    booking["boarding_cents"] = nights * store.as_int(booking["nightly_cents"])
    booking["walks_cents"] = walks * store.as_int(booking["walk_cents"])
    booking["total_cents"] = store.as_int(booking["boarding_cents"]) + store.as_int(
        booking["walks_cents"]
    )
    return booking


def book_kennel(
    conn: sqlite3.Connection,
    actor: str,
    *,
    run_id: int,
    customer_id: int,
    pet_name: str,
    species: str,
    weight_kg: int,
    vaccination_expires_on: str,
    starts_on: str,
    ends_on: str,
    walks_per_day: int = 0,
    care_notes: str = "",
) -> dict[str, object]:
    clean_pet = validate.require_text(pet_name, "pet_name", max_length=60)
    clean_species = validate.require_choice(species, "species", PET_SPECIES)
    validate.require_int_range(
        weight_kg,
        1,
        MAX_WEIGHT_KG,
        "invalid_pet_weight_kg",
        "weight_kg must be a whole number of kilograms",
        f"weight_kg must be between 1 and {MAX_WEIGHT_KG}",
    )
    validate.require_int_range(
        walks_per_day,
        0,
        MAX_WALKS_PER_DAY,
        "invalid_kennel_walks_per_day",
        "walks_per_day must be a whole number",
        f"walks_per_day must be between 0 and {MAX_WALKS_PER_DAY}",
    )
    notes = validate.require_text(care_notes, "care_notes", max_length=200) if care_notes else ""
    start, end = storage_common.parse_window(starts_on, ends_on)
    if (end - start).days > MAX_NIGHTS:
        raise ValidationError(
            "kennel_stay_too_long",
            f"a kennel stay is at most {MAX_NIGHTS} nights, not {(end - start).days}",
        )
    vaccination = validate.parse_date(vaccination_expires_on, "vaccination_expires_on")
    if vaccination < end:
        raise ValidationError(
            "kennel_vaccination_expired",
            f"vaccination expires {vaccination_expires_on} before checkout {ends_on}",
        )
    with store.write_transaction(conn):
        run = get_run(conn, run_id)
        customer = get_customer(conn, customer_id)
        store.require_state(customer, "active", "customer_not_active", "customer", customer_id)
        store.require_state(run, "available", "kennel_not_available", "kennel run", run["code"])
        if run["species"] != "mixed" and run["species"] != clean_species:
            raise ValidationError(
                "kennel_species_mismatch",
                f"kennel run {run['code']} takes {run['species']}s, not a {clean_species}",
            )
        if weight_kg > store.as_int(run["max_weight_kg"]):
            raise ValidationError(
                "pet_exceeds_kennel_weight",
                f"pet weighs {weight_kg} kg over run {run['code']} "
                f"rating {run['max_weight_kg']} kg",
            )
        storage_common.require_window_free(
            conn,
            storage_common.KENNELS,
            run_id,
            start,
            end,
            "kennel_occupied",
            f"kennel run {run['code']} already has booking {{clash}} in that window",
        )
        booking_id = store.insert_row(
            conn,
            "INSERT INTO kennel_bookings (run_id, customer_id, pet_name, species, "
            "weight_kg, vaccination_expires_on, starts_on, ends_on, walks_per_day, "
            "care_notes, nightly_cents, deposit_cents, walk_cents, deposit_status, "
            "status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "
            "'held', 'booked', ?)",
            (
                run_id,
                customer_id,
                clean_pet,
                clean_species,
                weight_kg,
                vaccination.isoformat(),
                start.isoformat(),
                end.isoformat(),
                walks_per_day,
                notes,
                store.as_int(run["nightly_cents"]),
                store.as_int(run["deposit_cents"]),
                store.as_int(run["walk_cents"]),
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "book",
            "kennel_booking",
            booking_id,
            f"run {run['code']} pet {clean_pet} {starts_on}..{ends_on}",
        )
    return get_booking(conn, booking_id)


_BOOKING_SELECT = (
    "SELECT b.*, r.code AS run_code, c.name AS customer_name "
    "FROM kennel_bookings b "
    "JOIN kennel_runs r ON r.id = b.run_id "
    "JOIN customers c ON c.id = b.customer_id "
)


def get_booking(conn: sqlite3.Connection, booking_id: int) -> dict[str, object]:
    return _decorate(
        storage_catalog.get_booking(
            conn, _BOOKING_SELECT, "b", booking_id, "booking_id", "kennel_booking"
        )
    )


def list_bookings(
    conn: sqlite3.Connection,
    *,
    run_id: int = 0,
    customer_id: int = 0,
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (status, "status", BOOKING_STATUSES))
    rows = storage_catalog.list_bookings(
        conn,
        _BOOKING_SELECT,
        [("b.run_id", run_id), ("b.customer_id", customer_id), ("b.status", status)],
        "b.starts_on, b.id",
        limit,
    )
    return [_decorate(row) for row in rows]


def _transition(
    conn: sqlite3.Connection,
    actor: str,
    booking_id: int,
    target: str,
    allowed_from: tuple[str, ...],
) -> dict[str, object]:
    return _decorate(
        storage_common.transition(
            conn,
            actor,
            "kennel_bookings",
            booking_id,
            target,
            get_booking,
            allowed_from,
            "invalid_kennel_transition",
            "kennel booking",
        )
    )


def check_in(conn: sqlite3.Connection, actor: str, booking_id: int) -> dict[str, object]:
    return _transition(conn, actor, booking_id, "checked_in", ("booked",))


def check_out(conn: sqlite3.Connection, actor: str, booking_id: int) -> dict[str, object]:
    return _transition(conn, actor, booking_id, "checked_out", ("checked_in",))


def cancel_booking(conn: sqlite3.Connection, actor: str, booking_id: int) -> dict[str, object]:
    return _transition(conn, actor, booking_id, "cancelled", ("booked",))


def _settle_deposit(
    conn: sqlite3.Connection, actor: str, booking_id: int, target: str
) -> dict[str, object]:
    with store.write_transaction(conn):
        booking = get_booking(conn, booking_id)
        if booking["deposit_status"] != "held":
            raise StateError(
                "kennel_deposit_settled",
                f"kennel booking {booking_id} deposit is already {booking['deposit_status']}",
            )
        if target == "forfeited" and booking["status"] != "checked_out":
            raise StateError(
                "kennel_deposit_not_forfeitable",
                f"kennel booking {booking_id} is {booking['status']}; "
                "only a checked-out stay can forfeit its deposit",
            )
        if target == "returned" and booking["status"] not in ("checked_out", "cancelled"):
            raise StateError(
                "kennel_deposit_not_returnable",
                f"kennel booking {booking_id} is {booking['status']}; "
                "check out or cancel it before returning the deposit",
            )
        conn.execute(
            "UPDATE kennel_bookings SET deposit_status = ? WHERE id = ?",
            (target, booking_id),
        )
        store.audit(
            conn,
            actor,
            f"deposit_{target}",
            "kennel_booking",
            booking_id,
            f"{booking['deposit_cents']} cents",
        )
    return get_booking(conn, booking_id)


def return_deposit(conn: sqlite3.Connection, actor: str, booking_id: int) -> dict[str, object]:
    return _settle_deposit(conn, actor, booking_id, "returned")


def forfeit_deposit(conn: sqlite3.Connection, actor: str, booking_id: int) -> dict[str, object]:
    return _settle_deposit(conn, actor, booking_id, "forfeited")


def invoice_booking(
    conn: sqlite3.Connection,
    actor: str,
    *,
    booking_id: int,
    due_date: str,
) -> dict[str, object]:
    """Invoice a checked-out stay once: boarding nights plus booked walks."""
    validate.parse_date(due_date, "due_date")
    with store.write_transaction(conn):
        booking = get_booking(conn, booking_id)
        store.require_state(
            booking, "checked_out", "kennel_booking_not_checked_out", "kennel booking", booking_id
        )
        if booking["invoiced_invoice_id"] is not None:
            raise StateError(
                "kennel_booking_already_invoiced",
                f"kennel booking {booking_id} is already invoiced",
            )
        if store.as_int(booking["total_cents"]) == 0:
            raise StateError(
                "no_kennel_charge",
                f"kennel booking {booking_id} totals zero; nothing to invoice",
            )
        lines = [
            (
                f"Kennel run {booking['run_code']} boarding {booking['pet_name']} "
                f"{booking['starts_on']}..{booking['ends_on']}",
                store.as_int(booking["nights"]),
                store.as_int(booking["nightly_cents"]),
            )
        ]
        if store.as_int(booking["walks_cents"]):
            lines.append(
                (
                    "Booked walks",
                    store.as_int(booking["walks"]),
                    store.as_int(booking["walk_cents"]),
                )
            )
        invoice = billing.create_invoice(
            conn,
            actor,
            customer_id=store.as_int(booking["customer_id"]),
            due_date=due_date,
            lines=lines,
        )
        store.mark_invoiced(conn, actor, "kennel_bookings", booking_id, store.as_int(invoice["id"]))
    return get_booking(conn, booking_id)


_CARE_SELECT = (
    "SELECT t.*, b.pet_name FROM kennel_care_logs t "
    "JOIN kennel_bookings b ON b.id = t.booking_id "
)


def record_care(
    conn: sqlite3.Connection,
    actor: str,
    *,
    booking_id: int,
    kind: str,
    at: str,
    notes: str = "",
) -> dict[str, object]:
    """Record one care event; only a checked-in pet can receive care."""
    clean_kind = validate.require_choice(kind, "kind", CARE_KINDS)
    recorded = parse_datetime(at, "at")
    clean_notes = validate.require_text(notes, "notes", max_length=200) if notes else ""
    with store.write_transaction(conn):
        booking = get_booking(conn, booking_id)
        store.require_state(
            booking, "checked_in", "kennel_pet_not_checked_in", "kennel booking", booking_id
        )
        log_id = store.insert_row(
            conn,
            "INSERT INTO kennel_care_logs (booking_id, kind, recorded_at, notes, "
            "created_at) VALUES (?, ?, ?, ?, ?)",
            (
                booking_id,
                clean_kind,
                recorded.strftime("%Y-%m-%dT%H:%M"),
                clean_notes,
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "record_care",
            "kennel_booking",
            booking_id,
            f"{clean_kind} at {at}",
        )
    return store.fetch_by_id(
        conn, _CARE_SELECT + "WHERE t.id = ?", log_id, "care_log_id", "kennel_care_log"
    )


def list_care_logs(
    conn: sqlite3.Connection,
    *,
    booking_id: int = 0,
    kind: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(limit, (kind, "kind", CARE_KINDS))
    return storage_catalog.list_bookings(
        conn,
        _CARE_SELECT,
        [("t.booking_id", booking_id), ("t.kind", kind)],
        "t.recorded_at, t.id",
        limit,
    )
