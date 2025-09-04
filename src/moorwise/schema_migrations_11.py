"""Append-only migrations 125 onwards.

Never edit a shipped migration; add the next one to the last chunk
module (or a new chunk) and keep versions contiguous from 1.
"""

from __future__ import annotations

MIGRATIONS_11: tuple[tuple[int, str], ...] = (
    (
        125,
        """
CREATE TABLE climbing_walls (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL
        CHECK (kind IN ('boulder', 'top-rope', 'lead', 'mixed')),
    height_cm INTEGER NOT NULL CHECK (height_cm BETWEEN 250 AND 2000),
    routes INTEGER NOT NULL CHECK (routes BETWEEN 1 AND 100),
    auto_belays INTEGER NOT NULL DEFAULT 0
        CHECK (auto_belays >= 0 AND auto_belays <= routes),
    harness_sets INTEGER NOT NULL DEFAULT 0
        CHECK (harness_sets >= 0 AND harness_sets <= capacity),
    shoe_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (shoe_pairs >= 0 AND shoe_pairs <= capacity),
    harness_cents INTEGER NOT NULL DEFAULT 0 CHECK (harness_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK ((kind = 'boulder' AND height_cm BETWEEN 250 AND 500
            AND auto_belays = 0)
        OR (kind != 'boulder' AND height_cm BETWEEN 600 AND 2000
            AND auto_belays >= 1))
);
CREATE INDEX climbing_walls_kind_status
    ON climbing_walls (kind, status, code);
CREATE TABLE climbing_bookings (
    id INTEGER PRIMARY KEY,
    wall_id INTEGER NOT NULL REFERENCES climbing_walls(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests > 0),
    discipline TEXT NOT NULL DEFAULT 'boulder'
        CHECK (discipline IN ('boulder', 'top-rope', 'lead')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced', 'all-levels')),
    instructor TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    routes_used INTEGER NOT NULL DEFAULT 1
        CHECK (routes_used BETWEEN 1 AND 100),
    auto_belays_used INTEGER NOT NULL DEFAULT 0
        CHECK (auto_belays_used >= 0 AND auto_belays_used <= guests),
    harnesses_used INTEGER NOT NULL DEFAULT 0
        CHECK (harnesses_used >= 0 AND harnesses_used <= guests),
    shoes_used INTEGER NOT NULL DEFAULT 0
        CHECK (shoes_used >= 0 AND shoes_used <= guests),
    harness_cents INTEGER NOT NULL DEFAULT 0 CHECK (harness_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((discipline = 'boulder' AND auto_belays_used = 0
            AND harnesses_used = 0)
        OR (discipline != 'boulder' AND harnesses_used = guests)),
    CHECK (discipline != 'lead' OR level != 'beginner' OR instructor != '')
);
CREATE INDEX climbing_bookings_wall_window
    ON climbing_bookings (wall_id, status, starts_at, ends_at);
CREATE INDEX climbing_bookings_customer
    ON climbing_bookings (customer_id, status);
        """,
    ),
)
