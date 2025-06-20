"""Export, import, backup, and restore.

Import is all-or-nothing: the whole file applies in one transaction, and an
unknown table or column fails the import instead of being silently dropped.
Backup uses SQLite's online backup API and verifies integrity before the
file is handed back. With a passphrase the verified backup is encrypted
(see ``encrypted_backup``); restore detects that format by its magic and
decrypts before the same integrity check.
"""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
from pathlib import Path

from moorwise import __version__, encrypted_backup
from moorwise.errors import EnvironmentProblem, ValidationError
from moorwise.store import audit, connect, integrity_ok, rows_to_dicts, utc_now, write_transaction

# Export order respects foreign keys on re-import.
TABLES = (
    "customers",
    "vessels",
    "berths",
    "reservations",
    "contracts",
    "invoices",
    "invoice_lines",
    "payments",
    "meter_readings",
    "work_orders",
    "waitlist",
    "audit_log",
    "contract_billing_periods",
    "fuel_tanks",
    "fuel_deliveries",
    "fuel_sales",
    "yard_spaces",
    "haul_outs",
    "staff",
    "shifts",
    "venues",
    "event_bookings",
    "access_passes",
    "seasonal_rates",
    "lockers",
    "locker_rentals",
    "service_bookings",
    "moorings",
    "mooring_stays",
    "credit_notes",
    "winter_spaces",
    "winter_bookings",
    "regattas",
    "regatta_entries",
    "deposits",
    "dunning_notices",
    "stack_slots",
    "stack_bookings",
    "stack_moves",
    "documents",
    "credit_limits",
    "pedestals",
    "pedestal_assignments",
    "listings",
    "offers",
    "plans",
    "plan_visits",
    "waste_containers",
    "waste_deposits",
    "waste_collections",
    "access_keys",
    "key_issues",
    "charter_boats",
    "charter_bookings",
    "sublets",
    "storm_events",
    "storm_actions",
    "membership_tiers",
    "memberships",
    "membership_invoices",
    "bank_lines",
    "incidents",
    "incident_notes",
    "tender_spots",
    "tender_assignments",
    "visitors",
    "actors",
    "actor_settings",
    "surveys",
    "survey_findings",
    "parking_zones",
    "parking_permits",
    "claims",
    "claim_payments",
    "comms",
    "comm_preferences",
    "quotes",
    "inspections",
    "inspection_items",
    "gift_cards",
    "gift_card_redemptions",
    "loyalty_accounts",
    "loyalty_events",
    "weather_readings",
    "equipment",
    "equipment_rentals",
    "cleaning_plans",
    "cleaning_jobs",
    "patrol_routes",
    "patrols",
    "patrol_checks",
    "products",
    "sales",
    "sale_lines",
    "machines",
    "laundry_cycles",
    "fuel_prices",
    "tide_events",
    "budgets",
    "expenses",
    "assets",
    "dredging_projects",
    "dredging_logs",
    "water_samples",
    "carts",
    "cart_checkouts",
    "ferry_routes",
    "ferry_trips",
    "ferry_tickets",
    "dive_jobs",
    "sail_jobs",
    "transport_jobs",
    "wifi_plans",
    "wifi_vouchers",
    "engine_jobs",
    "rigging_jobs",
    "rigging_items",
    "electronics_jobs",
    "valeting_packages",
    "valeting_jobs",
    "pilot_jobs",
    "tow_jobs",
    "dues_rates",
    "dues_charges",
    "salvage_cases",
    "antifouling_jobs",
    "carpentry_jobs",
    "plumbing_jobs",
    "upholstery_jobs",
    "shuttle_runs",
    "shuttle_bookings",
    "bikes",
    "bike_hires",
    "kayaks",
    "kayak_hires",
    "fishing_permits",
    "catch_logs",
    "paddleboards",
    "paddleboard_hires",
    "dinghies",
    "dinghy_hires",
    "tours",
    "tour_departures",
    "tour_tickets",
    "boat_shows",
    "exhibitor_stands",
    "jetskis",
    "jetski_hires",
    "parasail_slots",
    "parasail_bookings",
    "bait_items",
    "bait_batches",
    "bait_sales",
    "bait_sale_lines",
    "ramp_lanes",
    "ramp_slots",
    "ramp_permits",
    "picnic_areas",
    "picnic_bookings",
    "cranes",
    "crane_lifts",
    "buoys",
    "buoy_inspections",
    "buoy_defects",
    "buoy_work",
    "gym_rooms",
    "gym_equipment",
    "gym_bookings",
    "gym_booking_equipment",
    "clubhouse_rooms",
    "clubhouse_bookings",
    "catering_items",
    "clubhouse_catering_lines",
    "observatory_decks",
    "observatory_bookings",
    "sauna_rooms",
    "sauna_bookings",
    "helipads",
    "helipad_bookings",
    "trailer_bays",
    "trailer_bookings",
    "pool_lanes",
    "pool_bookings",
    "taxi_boats",
    "taxi_trips",
    "taxi_bookings",
    "courts",
    "court_bookings",
    "outboard_motors",
    "outboard_jobs",
    "bowling_lanes",
    "bowling_bookings",
    "pressure_units",
    "pressure_jobs",
    "bait_freezer_lockers",
    "bait_freezer_rentals",
    "bait_freezer_readings",
    "cinema_rooms",
    "cinema_screenings",
    "cinema_bookings",
    "arcade_rooms",
    "arcade_bookings",
    "library_rooms",
    "library_bookings",
    "kennel_runs",
    "kennel_bookings",
    "kennel_care_logs",
    "solar_arrays",
    "solar_cleaning_jobs",
)

# Columns added after exports already existed. A missing one imports as
# NULL (legacy audit rows without hashes, actors without a token or
# without an expiry) instead of failing the whole import; any other
# missing column is still refused.
_LEGACY_COLUMNS: dict[str, set[str]] = {
    "audit_log": {"prev_hash", "entry_hash"},
    "actors": {"token_hash", "token_expires_on"},
}


def _columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [str(row[1]) for row in conn.execute(f"PRAGMA table_info({table})")]


def _column_types(conn: sqlite3.Connection, table: str) -> dict[str, str]:
    return {str(row[1]): str(row[2]).upper() for row in conn.execute(f"PRAGMA table_info({table})")}


def _check_row_types(table: str, index: int, row: dict[str, object], types: dict[str, str]) -> None:
    """Refuse values whose JSON type cannot belong in the column.

    SQLite is not STRICT here, so without this a hand-edited export could
    store text in an INTEGER column and only fail much later.
    """
    for column, declared in types.items():
        value = row[column]
        if value is None:
            continue
        if "INT" in declared and (isinstance(value, bool) or not isinstance(value, int)):
            raise ValidationError(
                "invalid_export_row",
                f"{table} row {index}: {column} must be an integer",
            )
        if ("TEXT" in declared or "CHAR" in declared) and not isinstance(value, str):
            raise ValidationError(
                "invalid_export_row",
                f"{table} row {index}: {column} must be text",
            )


def export_data(conn: sqlite3.Connection) -> dict[str, object]:
    tables: dict[str, list[dict[str, object]]] = {}
    for table in TABLES:
        rows = conn.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall()  # noqa: S608
        tables[table] = [dict(row) for row in rows]
    return {
        "format": "moorwise-export",
        "version": __version__,
        "exported_at": utc_now(),
        "tables": tables,
    }


def export_json(conn: sqlite3.Connection) -> str:
    return json.dumps(export_data(conn), indent=2, sort_keys=True) + "\n"


def import_data(conn: sqlite3.Connection, actor: str, payload: object) -> dict[str, int]:
    if not isinstance(payload, dict) or payload.get("format") != "moorwise-export":
        raise ValidationError("invalid_export_format", "input is not a moorwise-export document")
    tables = payload.get("tables")
    if not isinstance(tables, dict):
        raise ValidationError("invalid_export_format", "export has no tables object")
    unknown = sorted(set(tables) - set(TABLES))
    if unknown:
        raise ValidationError(
            "unknown_export_table", f"unknown table(s) in export: {', '.join(unknown)}"
        )
    counts: dict[str, int] = {}
    with write_transaction(conn):
        existing = sum(
            int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])  # noqa: S608
            for table in TABLES
            if table != "audit_log"
        )
        if existing:
            raise ValidationError(
                "import_target_not_empty",
                "import requires an empty database; restore a backup to replace data",
            )
        for table in TABLES:
            rows = tables.get(table, [])
            if not isinstance(rows, list):
                raise ValidationError("invalid_export_format", f"table {table} is not a list")
            columns = _columns(conn, table)
            types = _column_types(conn, table)
            for index, row in enumerate(rows):
                if not isinstance(row, dict):
                    raise ValidationError(
                        "invalid_export_row", f"{table} row {index} is not an object"
                    )
                extra = sorted(set(row) - set(columns))
                missing = sorted(set(columns) - set(row))
                if set(missing) <= _LEGACY_COLUMNS.get(table, set()):
                    for column in missing:
                        row[column] = None
                    missing = []
                if extra or missing:
                    raise ValidationError(
                        "invalid_export_row",
                        f"{table} row {index}: extra={extra} missing={missing}",
                    )
                _check_row_types(table, index, row, types)
                placeholders = ", ".join("?" for _ in columns)
                try:
                    conn.execute(
                        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})",  # noqa: S608
                        [row[column] for column in columns],
                    )
                except sqlite3.IntegrityError as exc:
                    # FK, unique, CHECK and NOT NULL failures are the
                    # export's fault; name the exact row so a hand-edited
                    # file can be fixed without bisecting it. The outer
                    # transaction still rolls the whole import back.
                    raise ValidationError(
                        "invalid_export_row",
                        f"{table} row {index}: {exc}",
                    ) from exc
            counts[table] = len(rows)
        audit(conn, actor, "import", "database", 0, f"{sum(counts.values())} rows")
    return counts


def import_json(conn: sqlite3.Connection, actor: str, text: str) -> dict[str, int]:
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValidationError("invalid_json", f"input is not valid JSON: {exc}") from exc
    return import_data(conn, actor, payload)


def _create_private(path: Path) -> None:
    """Create the destination 0600 before any data lands in it."""
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)


def _unlink_temp(path: Path) -> None:
    """Remove a temp database and any WAL sidecars SQLite left."""
    for suffix in ("", "-wal", "-shm", "-journal"):
        Path(str(path) + suffix).unlink(missing_ok=True)


def _plain_backup(conn: sqlite3.Connection, dest: Path) -> None:
    """Write a verified plain backup into the created ``dest`` file."""
    target = sqlite3.connect(str(dest))
    try:
        conn.backup(target)
    except sqlite3.Error as exc:
        target.close()
        raise EnvironmentProblem("backup_failed", f"backup could not be written: {exc}") from exc
    target.close()
    check = connect(dest, read_only=True)
    try:
        ok = integrity_ok(check)
    finally:
        check.close()
    if not ok:
        raise EnvironmentProblem("backup_corrupt", "backup failed its integrity check")


def backup_database(
    conn: sqlite3.Connection, destination: str | Path, passphrase: str | None = None
) -> dict[str, object]:
    dest = Path(destination)
    if dest.exists():
        raise EnvironmentProblem("backup_exists", f"backup destination already exists: {dest}")
    if not dest.parent.exists():
        raise EnvironmentProblem(
            "backup_directory_missing", f"backup directory does not exist: {dest.parent}"
        )
    if passphrase is not None:
        encrypted_backup.require_passphrase(passphrase, creating=True)
    _create_private(dest)
    try:
        if passphrase is None:
            _plain_backup(conn, dest)
        else:
            # Encrypt only a backup that already passed integrity, and
            # keep the plaintext in a private temp file beside the
            # destination so it never crosses filesystems or lingers.
            fd, plain_name = tempfile.mkstemp(dir=dest.parent, prefix=".moorwise-backup-")
            os.close(fd)
            plain = Path(plain_name)
            try:
                _plain_backup(conn, plain)
                encrypted_backup.encrypt_file(plain, dest, passphrase)
            finally:
                _unlink_temp(plain)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    os.chmod(dest, 0o600)
    return {
        "path": str(dest),
        "bytes": dest.stat().st_size,
        "integrity": "ok",
        "encrypted": passphrase is not None,
    }


def _restore_plain(src: Path, dest: Path) -> None:
    source_conn = connect(src, read_only=True)
    try:
        if not integrity_ok(source_conn):
            raise EnvironmentProblem("backup_corrupt", f"backup {src} fails its integrity check")
        _create_private(dest)
        target = sqlite3.connect(str(dest))
        try:
            source_conn.backup(target)
        except sqlite3.Error as exc:
            target.close()
            dest.unlink(missing_ok=True)
            raise EnvironmentProblem(
                "restore_failed", f"restore could not be written: {exc}"
            ) from exc
        target.close()
    finally:
        source_conn.close()


def restore_database(
    source: str | Path, destination: str | Path, passphrase: str | None = None
) -> dict[str, object]:
    src = Path(source)
    dest = Path(destination)
    if not src.exists():
        raise EnvironmentProblem("backup_not_found", f"backup does not exist: {src}")
    if dest.exists():
        raise EnvironmentProblem(
            "restore_target_exists",
            f"restore target already exists: {dest}; move it aside first",
        )
    encrypted = encrypted_backup.is_encrypted_backup(src)
    if encrypted:
        secret = encrypted_backup.require_passphrase(passphrase, creating=False)
        fd, plain_name = tempfile.mkstemp(dir=dest.parent, prefix=".moorwise-restore-")
        os.close(fd)
        plain = Path(plain_name)
        try:
            encrypted_backup.decrypt_file(src, plain, secret)
            _restore_plain(plain, dest)
        finally:
            _unlink_temp(plain)
    else:
        _restore_plain(src, dest)
    os.chmod(dest, 0o600)
    return {
        "path": str(dest),
        "bytes": dest.stat().st_size,
        "integrity": "ok",
        "encrypted": encrypted,
    }


def list_audit(
    conn: sqlite3.Connection, *, entity: str = "", limit: int = 100
) -> list[dict[str, object]]:
    if limit <= 0:
        raise ValidationError("not_positive", "limit must be a positive integer")
    rows = conn.execute(
        "SELECT * FROM audit_log WHERE (? = '' OR entity = ?) ORDER BY rowid DESC LIMIT ?",
        (entity, entity, limit),
    ).fetchall()
    return rows_to_dicts(rows)
