"""Outboard motor servicing: registered motors and bench jobs.

An outboard is registered once, by its normalised serial number, to
the customer who owns it. A service job is then booked against that
motor and the same customer: the two must agree at booking time, so
an invoice can never land on the wrong account because the motor was
sold or reassigned after the work was scheduled. Only one job may be
open for a motor at a time -- the motor is either on the bench or it
is not -- and the lifecycle records that physical custody:
``scheduled -> received -> in_progress -> ready -> collected``, with
cancellation possible before work starts.

Labour, parts, consumables and disposal are priced separately when
the job is scheduled and never repriced. Invoicing a ready or
collected job raises one draft line per non-zero component, so the
customer can see the split; a job with every component at zero (a
goodwill check, say) completes normally but has nothing to invoice
and is refused rather than raising a zero invoice.

Completing an annual service resets the service clock: the next
service falls due 100 running hours later or twelve calendar months
after the ready date, whichever the operator reaches first. Other
kinds of work do not reset the clock.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from harborlog import jobs_common, store, validate
from harborlog.errors import ConflictError, ValidationError
from harborlog.outboard_motors import get_motor
from harborlog.storage_common import add_months

JOB_KINDS = (
    "annual_service",
    "diagnostic",
    "impeller",
    "gear_oil",
    "spark_plugs",
    "winterisation",
    "repair",
)
JOB_STATUSES = ("scheduled", "received", "in_progress", "ready", "collected", "cancelled")
OPEN_STATUSES = ("scheduled", "received", "in_progress", "ready")
SERVICE_INTERVAL_HOURS = 100
SERVICE_INTERVAL_MONTHS = 12

_KIND_LABELS = {
    "annual_service": "annual service",
    "diagnostic": "diagnostic",
    "impeller": "impeller replacement",
    "gear_oil": "gear oil change",
    "spark_plugs": "spark plug replacement",
    "winterisation": "winterisation",
    "repair": "repair",
}
_COMPONENTS = (
    ("labour_cents", "labour"),
    ("parts_cents", "parts"),
    ("consumables_cents", "consumables"),
    ("disposal_cents", "disposal"),
)

_JOB_SELECT = (
    "SELECT j.*, m.serial_number AS serial_number, m.make AS make, "
    "m.model AS model, c.name AS customer_name, "
    "j.labour_cents + j.parts_cents + j.consumables_cents "
    "+ j.disposal_cents AS total_cents "
    "FROM outboard_jobs j JOIN outboard_motors m ON m.id = j.motor_id "
    "JOIN customers c ON c.id = j.customer_id"
)


def schedule_job(
    conn: sqlite3.Connection,
    actor: str,
    *,
    motor_id: int,
    customer_id: int,
    kind: str,
    scheduled_on: str,
    promised_on: str,
    engine_hours: int,
    labour_cents: int,
    parts_cents: int,
    consumables_cents: int,
    disposal_cents: int,
) -> dict[str, object]:
    """Book bench work for an active motor owned by an active customer."""
    validate.require_choice(kind, "kind", JOB_KINDS)
    scheduled = validate.parse_date(scheduled_on, "scheduled_on")
    promised = validate.parse_date(promised_on, "promised_on")
    if promised < scheduled:
        raise ValidationError(
            "invalid_interval",
            f"promised_on must not be before scheduled_on "
            f"(got {scheduled.isoformat()} to {promised.isoformat()})",
        )
    validate.require_non_negative(engine_hours, "engine_hours")
    for value, field in (
        (labour_cents, "labour_cents"),
        (parts_cents, "parts_cents"),
        (consumables_cents, "consumables_cents"),
        (disposal_cents, "disposal_cents"),
    ):
        jobs_common.require_cents(value, field)
    with store.write_transaction(conn):
        motor = get_motor(conn, motor_id)
        jobs_common.require_active_customer(conn, customer_id)
        if store.as_int(motor["customer_id"]) != customer_id:
            raise ConflictError(
                "outboard_motor_customer_mismatch",
                f"outboard motor {motor_id} belongs to customer "
                f"{motor['customer_id']}, not customer {customer_id}",
            )
        store.require_state(
            motor, "active", "outboard_motor_not_active", "outboard_motor", motor_id
        )
        clash = store.fetch_first(
            conn,
            "SELECT id FROM outboard_jobs WHERE motor_id = ? "
            "AND status IN ('scheduled', 'received', 'in_progress', 'ready') "
            "ORDER BY id LIMIT 1",
            (motor_id,),
        )
        if clash is not None:
            raise ConflictError(
                "outboard_job_already_open",
                f"outboard motor {motor_id} already has open job {clash[0]}",
            )
        job_id = store.insert_row(
            conn,
            "INSERT INTO outboard_jobs (motor_id, customer_id, kind, scheduled_on, "
            "promised_on, engine_hours, status, labour_cents, parts_cents, "
            "consumables_cents, disposal_cents, invoice_id, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'scheduled', ?, ?, ?, ?, NULL, ?)",
            (
                motor_id,
                customer_id,
                kind,
                scheduled.isoformat(),
                promised.isoformat(),
                engine_hours,
                labour_cents,
                parts_cents,
                consumables_cents,
                disposal_cents,
                store.utc_now(),
            ),
        )
        store.audit(
            conn,
            actor,
            "schedule",
            "outboard_job",
            job_id,
            f"{kind} {motor['serial_number']} {scheduled.isoformat()} "
            f"promised {promised.isoformat()} at {engine_hours}h",
        )
    return get_job(conn, job_id)


def get_job(conn: sqlite3.Connection, job_id: int) -> dict[str, object]:
    return jobs_common.get_record(conn, _JOB_SELECT, job_id, "job_id", "outboard_job")


def list_jobs(
    conn: sqlite3.Connection,
    *,
    motor_id: int = 0,
    customer_id: int = 0,
    kind: str = "",
    status: str = "",
    limit: int = 500,
) -> list[dict[str, object]]:
    store.require_list_options(
        limit,
        (kind, "kind", JOB_KINDS),
        (status, "status", JOB_STATUSES),
    )
    for value, field in ((motor_id, "motor_id"), (customer_id, "customer_id")):
        if isinstance(value, bool) or value < 0:
            raise ValidationError("negative_value", f"{field} must not be negative")
    return jobs_common.list_filtered(
        conn,
        _JOB_SELECT,
        [
            ("j.motor_id", motor_id),
            ("j.customer_id", customer_id),
            ("j.kind", kind),
            ("j.status", status),
        ],
        "j.scheduled_on, j.id",
        limit,
    )


def _transition_date(on_date: str, field: str) -> date:
    if on_date:
        return validate.parse_date(on_date, field)
    return date.today()


def _move(
    conn: sqlite3.Connection,
    actor: str,
    job_id: int,
    *,
    allowed: tuple[str, ...],
    target: str,
    action: str,
    on_date: str = "",
    date_field: str = "",
    after_field: str = "",
) -> dict[str, object]:
    """A dated lifecycle move; dates never run backwards."""
    moved = _transition_date(on_date, date_field or "on_date") if date_field else None
    with store.write_transaction(conn):
        job = get_job(conn, job_id)
        store.require_state(
            job, allowed, "invalid_outboard_job_transition", "outboard_job", job_id, target
        )
        extra: dict[str, object] = {}
        if moved is not None:
            if after_field:
                previous = validate.parse_date(str(job[after_field]), after_field)
                if moved < previous:
                    raise ValidationError(
                        "invalid_interval",
                        f"{date_field} must not be before {after_field} "
                        f"(got {previous.isoformat()} to {moved.isoformat()})",
                    )
            extra[date_field] = moved.isoformat()
            if target == "ready" and job["kind"] == "annual_service":
                extra["next_service_due_hours"] = (
                    store.as_int(job["engine_hours"]) + SERVICE_INTERVAL_HOURS
                )
                extra["next_service_due_on"] = add_months(
                    moved, SERVICE_INTERVAL_MONTHS
                ).isoformat()
        jobs_common.update_status(
            conn,
            actor,
            "outboard_jobs",
            "outboard_job",
            job_id,
            target,
            action,
            moved.isoformat() if moved is not None else "",
            extra=extra,
        )
    return get_job(conn, job_id)


def receive_job(
    conn: sqlite3.Connection, actor: str, job_id: int, on_date: str = ""
) -> dict[str, object]:
    """Take physical custody of the motor on the bench."""
    return _move(
        conn,
        actor,
        job_id,
        allowed=("scheduled",),
        target="received",
        action="receive",
        on_date=on_date,
        date_field="received_on",
        after_field="scheduled_on",
    )


def start_job(
    conn: sqlite3.Connection, actor: str, job_id: int, on_date: str = ""
) -> dict[str, object]:
    """Start work on a received motor."""
    return _move(
        conn,
        actor,
        job_id,
        allowed=("received",),
        target="in_progress",
        action="start",
        on_date=on_date,
        date_field="started_on",
        after_field="received_on",
    )


def ready_job(
    conn: sqlite3.Connection, actor: str, job_id: int, on_date: str = ""
) -> dict[str, object]:
    """Mark work finished; an annual service resets the service clock."""
    return _move(
        conn,
        actor,
        job_id,
        allowed=("in_progress",),
        target="ready",
        action="ready",
        on_date=on_date,
        date_field="ready_on",
        after_field="started_on",
    )


def collect_job(
    conn: sqlite3.Connection, actor: str, job_id: int, on_date: str = ""
) -> dict[str, object]:
    """Hand a ready motor back to its owner."""
    return _move(
        conn,
        actor,
        job_id,
        allowed=("ready",),
        target="collected",
        action="collect",
        on_date=on_date,
        date_field="collected_on",
        after_field="ready_on",
    )


def cancel_job(conn: sqlite3.Connection, actor: str, job_id: int) -> dict[str, object]:
    """Cancel before work starts; the motor is never billed."""
    return _move(
        conn,
        actor,
        job_id,
        allowed=("scheduled", "received"),
        target="cancelled",
        action="cancel",
    )


def invoice_job(
    conn: sqlite3.Connection, actor: str, *, job_id: int, due_date: str
) -> dict[str, object]:
    """Invoice a ready or collected job once, component by component.

    A zero component raises no line; a job with every component at
    zero has nothing to bill and is refused whole.
    """
    with jobs_common.invoicing(
        conn,
        "outboard_job",
        job_id,
        get_job,
        due_date,
        ("ready", "collected"),
        "outboard_job_not_ready",
    ) as job:
        total = store.as_int(job["total_cents"])
        jobs_common.require_charge(
            total, "no_outboard_charge", f"outboard job {job_id} has no charge"
        )
        label = (
            f"Outboard {_KIND_LABELS[str(job['kind'])]} "
            f"{job['make']} {job['model']} {job['serial_number']} {job['scheduled_on']}"
        )
        lines = [
            (f"{label} {name}", 1, store.as_int(job[field]))
            for field, name in _COMPONENTS
            if store.as_int(job[field]) > 0
        ]
        jobs_common.link_invoice(
            conn,
            actor,
            "outboard_jobs",
            "outboard_job",
            job_id,
            store.as_int(job["customer_id"]),
            due_date,
            lines,
        )
    return get_job(conn, job_id)


def overdue_jobs(conn: sqlite3.Connection, today: date | None = None) -> list[dict[str, object]]:
    """Unfinished jobs past their promised date, oldest promise first.

    A job promised today is not overdue yet; ready work awaiting
    collection is finished, so it never appears here.
    """
    return jobs_common.overdue_records(
        conn,
        _JOB_SELECT,
        jobs_common.require_today(today),
        "j.status IN ('scheduled', 'received', 'in_progress')",
        "j.promised_on",
        "j.promised_on, j.id",
    )
