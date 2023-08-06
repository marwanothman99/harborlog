"""Database schema: append-only migrations.

Never edit a shipped migration; add the next one. Versions must stay
contiguous from 1, which store.migrate checks before applying anything.
"""

from __future__ import annotations

# Append-only migrations. Never edit a shipped migration; add the next one.
MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        1,
        """
        CREATE TABLE customers (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            phone TEXT NOT NULL DEFAULT '',
            kind TEXT NOT NULL CHECK (kind IN ('individual', 'company')),
            status TEXT NOT NULL CHECK (status IN ('active', 'suspended', 'closed')),
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE TABLE vessels (
            id INTEGER PRIMARY KEY,
            customer_id INTEGER NOT NULL REFERENCES customers(id),
            name TEXT NOT NULL,
            registration TEXT NOT NULL UNIQUE,
            vessel_type TEXT NOT NULL,
            length_cm INTEGER NOT NULL CHECK (length_cm > 0),
            beam_cm INTEGER NOT NULL CHECK (beam_cm > 0),
            draft_cm INTEGER NOT NULL CHECK (draft_cm > 0),
            insurance_expiry TEXT,
            status TEXT NOT NULL CHECK (status IN ('active', 'sold', 'removed')),
            created_at TEXT NOT NULL
        );
        CREATE TABLE berths (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            pontoon TEXT NOT NULL,
            length_cm INTEGER NOT NULL CHECK (length_cm > 0),
            beam_cm INTEGER NOT NULL CHECK (beam_cm > 0),
            draft_cm INTEGER NOT NULL CHECK (draft_cm > 0),
            has_power INTEGER NOT NULL CHECK (has_power IN (0, 1)),
            has_water INTEGER NOT NULL CHECK (has_water IN (0, 1)),
            nightly_cents INTEGER NOT NULL CHECK (nightly_cents >= 0),
            status TEXT NOT NULL CHECK (status IN ('available', 'maintenance', 'closed')),
            created_at TEXT NOT NULL
        );
        """,
    ),
    (
        2,
        """
        CREATE TABLE reservations (
            id INTEGER PRIMARY KEY,
            vessel_id INTEGER NOT NULL REFERENCES vessels(id),
            berth_id INTEGER NOT NULL REFERENCES berths(id),
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN
                ('booked', 'checked_in', 'completed', 'cancelled', 'no_show')),
            quoted_cents INTEGER NOT NULL CHECK (quoted_cents >= 0),
            created_at TEXT NOT NULL,
            CHECK (end_date > start_date)
        );
        CREATE INDEX reservations_berth_dates
            ON reservations (berth_id, start_date, end_date);
        CREATE TABLE contracts (
            id INTEGER PRIMARY KEY,
            vessel_id INTEGER NOT NULL REFERENCES vessels(id),
            berth_id INTEGER NOT NULL REFERENCES berths(id),
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            monthly_cents INTEGER NOT NULL CHECK (monthly_cents >= 0),
            deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
            status TEXT NOT NULL CHECK (status IN
                ('draft', 'active', 'ended', 'terminated')),
            created_at TEXT NOT NULL,
            CHECK (end_date > start_date)
        );
        CREATE INDEX contracts_berth_dates ON contracts (berth_id, start_date, end_date);
        """,
    ),
    (
        3,
        """
        CREATE TABLE invoices (
            id INTEGER PRIMARY KEY,
            customer_id INTEGER NOT NULL REFERENCES customers(id),
            issued_date TEXT,
            due_date TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN
                ('draft', 'issued', 'partial', 'paid', 'void')),
            created_at TEXT NOT NULL
        );
        CREATE TABLE invoice_lines (
            id INTEGER PRIMARY KEY,
            invoice_id INTEGER NOT NULL REFERENCES invoices(id),
            description TEXT NOT NULL,
            quantity INTEGER NOT NULL CHECK (quantity > 0),
            unit_cents INTEGER NOT NULL CHECK (unit_cents >= 0)
        );
        CREATE TABLE payments (
            id INTEGER PRIMARY KEY,
            invoice_id INTEGER NOT NULL REFERENCES invoices(id),
            amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
            method TEXT NOT NULL CHECK (method IN ('card', 'transfer', 'cash', 'other')),
            received_date TEXT NOT NULL,
            reference TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE TABLE meter_readings (
            id INTEGER PRIMARY KEY,
            berth_id INTEGER NOT NULL REFERENCES berths(id),
            utility TEXT NOT NULL CHECK (utility IN ('electricity', 'water')),
            reading INTEGER NOT NULL CHECK (reading >= 0),
            reading_date TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE (berth_id, utility, reading_date)
        );
        """,
    ),
    (
        4,
        """
        CREATE TABLE work_orders (
            id INTEGER PRIMARY KEY,
            berth_id INTEGER REFERENCES berths(id),
            vessel_id INTEGER REFERENCES vessels(id),
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            priority TEXT NOT NULL CHECK (priority IN ('low', 'normal', 'high', 'urgent')),
            status TEXT NOT NULL CHECK (status IN
                ('open', 'in_progress', 'blocked', 'done', 'cancelled')),
            assignee TEXT NOT NULL DEFAULT '',
            due_date TEXT,
            estimated_cents INTEGER NOT NULL DEFAULT 0 CHECK (estimated_cents >= 0),
            actual_cents INTEGER CHECK (actual_cents >= 0),
            created_at TEXT NOT NULL,
            completed_at TEXT,
            CHECK (berth_id IS NOT NULL OR vessel_id IS NOT NULL)
        );
        CREATE TABLE waitlist (
            id INTEGER PRIMARY KEY,
            vessel_id INTEGER NOT NULL REFERENCES vessels(id),
            desired_start TEXT NOT NULL,
            desired_end TEXT NOT NULL,
            needs_power INTEGER NOT NULL CHECK (needs_power IN (0, 1)),
            needs_water INTEGER NOT NULL CHECK (needs_water IN (0, 1)),
            status TEXT NOT NULL CHECK (status IN ('waiting', 'offered', 'placed', 'withdrawn')),
            created_at TEXT NOT NULL,
            CHECK (desired_end > desired_start)
        );
        CREATE TABLE audit_log (
            id INTEGER PRIMARY KEY,
            actor TEXT NOT NULL,
            action TEXT NOT NULL,
            entity TEXT NOT NULL,
            entity_id INTEGER NOT NULL,
            detail TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX audit_entity ON audit_log (entity, entity_id);
        """,
    ),
    (
        5,
        """
        ALTER TABLE reservations ADD COLUMN deposit_cents INTEGER NOT NULL DEFAULT 0
            CHECK (deposit_cents >= 0);
        ALTER TABLE work_orders ADD COLUMN recurrence_days INTEGER
            CHECK (recurrence_days > 0);
        """,
    ),
    (
        6,
        """
        CREATE TABLE contract_billing_periods (
            id INTEGER PRIMARY KEY,
            contract_id INTEGER NOT NULL REFERENCES contracts(id),
            period_start TEXT NOT NULL,
            period_end TEXT NOT NULL,
            invoice_id INTEGER NOT NULL REFERENCES invoices(id),
            created_at TEXT NOT NULL,
            CHECK (period_end > period_start),
            UNIQUE (contract_id, period_start, period_end)
        );
        """,
    ),
)
