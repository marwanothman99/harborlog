"""CSV import and export for the standing records.

Import is row-oriented: each row runs under its own savepoint, valid rows
commit, and every rejected row is reported with its line number and the
typed error code. A partial import is reported as partial, never dressed
up as a success.
"""

from __future__ import annotations

import csv
import io
import sqlite3
from collections.abc import Callable

from harborlog.errors import MoorwiseError, ValidationError
from harborlog.registry import create_berth, create_customer, list_berths, list_customers
from harborlog.store import write_transaction

CUSTOMER_FIELDS = ("name", "email", "kind")
BERTH_FIELDS = (
    "code",
    "pontoon",
    "length_cm",
    "beam_cm",
    "draft_cm",
    "nightly_cents",
    "has_power",
    "has_water",
)


def _to_csv(fields: tuple[str, ...], rows: list[dict[str, object]]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(fields), extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({field: row.get(field, "") for field in fields})
    return buffer.getvalue()


def export_customers_csv(conn: sqlite3.Connection) -> str:
    return _to_csv(CUSTOMER_FIELDS, list_customers(conn, limit=100_000))


def export_berths_csv(conn: sqlite3.Connection) -> str:
    return _to_csv(BERTH_FIELDS, list_berths(conn, limit=100_000))


def _read_rows(text: str, fields: tuple[str, ...]) -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise ValidationError("invalid_csv", "CSV file has no header row")
    missing = [field for field in fields if field not in reader.fieldnames]
    if missing:
        raise ValidationError("invalid_csv", f"CSV header is missing columns: {', '.join(missing)}")
    return [{field: (row.get(field) or "").strip() for field in fields} for row in reader]


def _import_rows(
    conn: sqlite3.Connection,
    rows: list[dict[str, str]],
    create: Callable[[dict[str, str]], None],
) -> dict[str, object]:
    imported = 0
    errors: list[dict[str, object]] = []
    with write_transaction(conn):
        for index, row in enumerate(rows, start=2):
            conn.execute("SAVEPOINT csv_row")
            try:
                create(row)
                imported += 1
            except (MoorwiseError, sqlite3.IntegrityError) as exc:
                if isinstance(exc, sqlite3.IntegrityError):
                    exc = ValidationError("invalid_csv_row", str(exc))
                conn.execute("ROLLBACK TO csv_row")
                errors.append({"row": index, "error": exc.code, "message": exc.message})
            finally:
                conn.execute("RELEASE csv_row")
    return {"imported": imported, "errors": errors}


def import_customers_csv(conn: sqlite3.Connection, actor: str, text: str) -> dict[str, object]:
    rows = _read_rows(text, CUSTOMER_FIELDS)

    def create(row: dict[str, str]) -> None:
        create_customer(
            conn,
            actor,
            name=row["name"],
            email=row["email"],
            kind=row["kind"] or "individual",
        )

    return _import_rows(conn, rows, create)


def _int_field(row: dict[str, str], field: str) -> int:
    try:
        return int(row[field])
    except ValueError:
        raise ValidationError(
            "invalid_csv_number", f"{field} must be an integer: {row[field]!r}"
        ) from None


def _bool_field(row: dict[str, str], field: str) -> bool:
    value = row[field].lower()
    if value in {"1", "true", "yes"}:
        return True
    if value in {"0", "false", "no", ""}:
        return False
    raise ValidationError("invalid_csv_boolean", f"{field} must be true/false: {row[field]!r}")


def import_berths_csv(conn: sqlite3.Connection, actor: str, text: str) -> dict[str, object]:
    rows = _read_rows(text, BERTH_FIELDS)

    def create(row: dict[str, str]) -> None:
        create_berth(
            conn,
            actor,
            code=row["code"],
            pontoon=row["pontoon"],
            length_cm=_int_field(row, "length_cm"),
            beam_cm=_int_field(row, "beam_cm"),
            draft_cm=_int_field(row, "draft_cm"),
            nightly_cents=_int_field(row, "nightly_cents"),
            has_power=_bool_field(row, "has_power"),
            has_water=_bool_field(row, "has_water"),
        )

    return _import_rows(conn, rows, create)
