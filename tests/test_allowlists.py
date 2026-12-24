"""Exhaustive allowlist-versus-schema tests.

Generic writers interpolate table and column names into SQL, so
every name they may use sits in a closed allowlist module. These
tests tie each allowlist to the migrated schema: a renamed or
dropped table or column, a new table missing from the export
list, or an export order that breaks foreign keys on re-import
fails here instead of at runtime.
"""

import sqlite3

from harborlog import (
    booking_tables,
    hire_spec,
    jobs_common,
    storage_catalog,
    storage_common,
    store_tables,
    venue_tables,
    window_common,
)
from harborlog.transfer_tables import TABLES
from harborlog.venue_columns import BOOKING_COLUMNS
from harborlog.venue_extra_columns import EXTRA_COLUMNS


def _schema(conn: sqlite3.Connection) -> dict[str, set[str]]:
    tables = [
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'" " AND name NOT LIKE 'sqlite_%'"
        )
    ]
    return {
        table: {row[1] for row in conn.execute(f"PRAGMA table_info({table})")} for table in tables
    }


def test_export_tables_cover_the_whole_schema(conn: sqlite3.Connection) -> None:
    schema = _schema(conn)
    # Migration bookkeeping is recreated on import, never exported.
    del schema["schema_migrations"]
    assert len(TABLES) == len(set(TABLES)), "duplicate export table"
    assert set(TABLES) == set(schema), (
        f"missing from export: {sorted(set(schema) - set(TABLES))}; "
        f"not in schema: {sorted(set(TABLES) - set(schema))}"
    )


def test_export_order_respects_foreign_keys(conn: sqlite3.Connection) -> None:
    position = {table: index for index, table in enumerate(TABLES)}
    violations = []
    for table in TABLES:
        for fk in conn.execute(f"PRAGMA foreign_key_list({table})"):
            target = fk[2]
            if target != table and position[target] > position[table]:
                violations.append((table, target))
    assert violations == []


def test_store_table_allowlists_match_schema(conn: sqlite3.Connection) -> None:
    schema = _schema(conn)
    for table in store_tables.UNIQUE_TABLES:
        assert table in schema, table
        assert {"code", "name", "email"} & schema[table], table
    for table in store_tables.STATUS_TABLES:
        assert "status" in schema.get(table, set()), table
    for table in store_tables.INVOICED_TABLES:
        assert {"id", "invoiced_invoice_id"} <= schema.get(table, set()), table
    for table in store_tables.RECORD_TABLES:
        assert table in schema, table
        # loyalty_accounts is keyed by customer, not a surrogate id.
        key = "customer_id" if table == "loyalty_accounts" else "id"
        assert key in schema[table], table
    every_column = set().union(*schema.values())
    assert every_column >= store_tables.COUNT_COLUMNS
    assert every_column >= store_tables.SUM_COLUMNS
    assert every_column >= store_tables.SUM_INVOICE_COLUMNS


def test_booking_table_allowlists_match_schema(conn: sqlite3.Connection) -> None:
    schema = _schema(conn)
    for table in booking_tables.STATUS_ENTITIES:
        assert "status" in schema.get(table, set()), table
    for table, column in booking_tables.BOOKING_PARENTS.items():
        assert column in schema.get(table, set()), (table, column)
    for table in booking_tables.COUNT_TABLES:
        assert "status" in schema.get(table, set()), table
    for table, column in booking_tables.PRICE_COLUMNS:
        assert column in schema.get(table, set()), (table, column)
    for table in booking_tables.UNIQUE_CODE_TABLES:
        assert "code" in schema.get(table, set()), table
    for table, column in booking_tables.WINDOW_TABLES:
        assert {column, "starts_at", "ends_at", "status"} <= schema.get(table, set()), table
    for table in booking_tables.REVENUE_TABLES:
        assert {"starts_at", "invoiced_invoice_id"} <= schema.get(table, set()), table


def test_venue_allowlists_match_schema(conn: sqlite3.Connection) -> None:
    schema = _schema(conn)
    for table in venue_tables.VENUE_TABLES:
        assert {"code", "status"} <= schema.get(table, set()), table
    every_column = set().union(*schema.values())
    assert every_column >= venue_tables.FILTER_COLUMNS
    assert every_column >= BOOKING_COLUMNS
    assert every_column >= EXTRA_COLUMNS
    assert every_column >= venue_tables.REPORT_COLUMNS


def test_hire_window_storage_and_job_allowlists_match_schema(
    conn: sqlite3.Connection,
) -> None:
    schema = _schema(conn)
    every_column = set().union(*schema.values())
    for table in hire_spec.FLEET_TABLES | hire_spec.HIRE_TABLES:
        assert "status" in schema.get(table, set()), table
    assert every_column >= hire_spec.COLUMNS
    for table in window_common._LIST_TABLES:
        assert table in schema, table
    for table, column in window_common._WINDOW_TABLES:
        assert column in schema.get(table, set()), (table, column)
    for table, column in window_common._UNIQUE_COLUMNS:
        assert column in schema.get(table, set()), (table, column)
    for table in window_common._STATUS_ENTITIES:
        assert "status" in schema.get(table, set()), table
    for table, column in window_common._INVOICE_COLUMNS:
        assert column in schema.get(table, set()), (table, column)
    for table in storage_common.RESOURCE_TABLES | storage_common.BOOKING_TABLES:
        assert table in schema, table
    assert every_column >= storage_common.BOOKING_FKS
    assert every_column >= storage_catalog._CREATE_COLUMNS
    assert every_column >= storage_catalog._FILTER_COLUMNS
    for ordering in storage_catalog._ORDERINGS:
        for column in ordering.split(", "):
            assert column in every_column, ordering
    for table in jobs_common._JOB_TABLES:
        assert table in schema, table
