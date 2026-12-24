import sqlite3
from collections.abc import Iterator

import pytest

from harborlog.registry import create_berth, create_customer, create_vessel
from harborlog.store import connect

ACTOR = "test-operator"


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    yield connection
    connection.close()


@pytest.fixture()
def seeded(conn: sqlite3.Connection) -> sqlite3.Connection:
    """One customer, one 10m vessel, one berth that fits it."""
    create_customer(conn, ACTOR, name="Ada Lovelace", email="ada@example.com")
    create_vessel(
        conn,
        ACTOR,
        customer_id=1,
        name="Analytical",
        registration="REG-1",
        length_cm=1000,
        beam_cm=350,
        draft_cm=180,
        insurance_expiry="2027-12-31",
    )
    create_berth(
        conn,
        ACTOR,
        code="A1",
        pontoon="A",
        length_cm=1200,
        beam_cm=450,
        draft_cm=250,
        nightly_cents=4500,
        has_power=True,
        has_water=True,
    )
    return conn
