"""Append-only migrations 66-79.

Never edit a shipped migration; add the next one to the last chunk
module (or a new chunk) and keep versions contiguous from 1.
"""

from __future__ import annotations

MIGRATIONS_5: tuple[tuple[int, str], ...] = (
    (
        66,
        """
CREATE TABLE rigging_jobs (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    kind TEXT NOT NULL
        CHECK (kind IN ('standing', 'running', 'tuning', 'inspection')),
    scheduled_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'done', 'cancelled')),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (invoice_id IS NULL OR status = 'done')
);
CREATE TABLE rigging_items (
    id INTEGER PRIMARY KEY,
    job_id INTEGER NOT NULL REFERENCES rigging_jobs(id),
    description TEXT NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_cents INTEGER NOT NULL CHECK (unit_cents >= 0),
    created_at TEXT NOT NULL
);
CREATE INDEX rigging_jobs_status_date
    ON rigging_jobs (status, scheduled_on);
CREATE INDEX rigging_jobs_vessel_date
    ON rigging_jobs (vessel_id, scheduled_on);
CREATE INDEX rigging_jobs_customer_status
    ON rigging_jobs (customer_id, status);
CREATE INDEX rigging_items_job
    ON rigging_items (job_id);
        """,
    ),
    (
        67,
        """
CREATE TABLE electronics_jobs (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    device TEXT NOT NULL,
    kind TEXT NOT NULL
        CHECK (kind IN ('install', 'repair', 'calibrate')),
    scheduled_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'done', 'cancelled')),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    warranty_months INTEGER NOT NULL DEFAULT 12
        CHECK (warranty_months >= 0),
    completed_on TEXT,
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((status = 'done') = (completed_on IS NOT NULL)),
    CHECK (invoice_id IS NULL OR status = 'done')
);
CREATE INDEX electronics_jobs_status_date
    ON electronics_jobs (status, scheduled_on);
CREATE INDEX electronics_jobs_vessel_date
    ON electronics_jobs (vessel_id, scheduled_on);
CREATE INDEX electronics_jobs_customer_status
    ON electronics_jobs (customer_id, status);
CREATE INDEX electronics_jobs_kind_status
    ON electronics_jobs (kind, status);
        """,
    ),
    (
        68,
        """
CREATE TABLE valeting_packages (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    hours_x10 INTEGER NOT NULL CHECK (hours_x10 > 0),
    created_at TEXT NOT NULL
);
CREATE TABLE valeting_jobs (
    id INTEGER PRIMARY KEY,
    package_id INTEGER NOT NULL REFERENCES valeting_packages(id),
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    scheduled_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'done', 'cancelled')),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (invoice_id IS NULL OR status = 'done')
);
CREATE INDEX valeting_jobs_status_date
    ON valeting_jobs (status, scheduled_on);
CREATE INDEX valeting_jobs_vessel_date
    ON valeting_jobs (vessel_id, scheduled_on);
CREATE INDEX valeting_jobs_customer_status
    ON valeting_jobs (customer_id, status);
CREATE INDEX valeting_jobs_package_status
    ON valeting_jobs (package_id, status);
        """,
    ),
    (
        69,
        """
CREATE TABLE pilot_jobs (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    pilot_name TEXT NOT NULL,
    from_location TEXT NOT NULL,
    to_location TEXT NOT NULL,
    scheduled_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'completed', 'cancelled')),
    fee_cents INTEGER NOT NULL CHECK (fee_cents >= 0),
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (invoice_id IS NULL OR status = 'completed')
);
CREATE INDEX pilot_jobs_pilot_time
    ON pilot_jobs (pilot_name, status, scheduled_at);
CREATE INDEX pilot_jobs_status_time
    ON pilot_jobs (status, scheduled_at);
CREATE INDEX pilot_jobs_vessel_time
    ON pilot_jobs (vessel_id, scheduled_at);
CREATE INDEX pilot_jobs_customer_status
    ON pilot_jobs (customer_id, status);
        """,
    ),
    (
        70,
        """
CREATE TABLE tow_jobs (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    tug_name TEXT NOT NULL,
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    distance_km INTEGER NOT NULL CHECK (distance_km > 0),
    scheduled_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'in_tow', 'delivered', 'cancelled')),
    rate_cents_per_km INTEGER NOT NULL CHECK (rate_cents_per_km >= 0),
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (invoice_id IS NULL OR status = 'delivered')
);
CREATE INDEX tow_jobs_status_scheduled
    ON tow_jobs (status, scheduled_on);
CREATE INDEX tow_jobs_tug_scheduled
    ON tow_jobs (tug_name, scheduled_on);
CREATE INDEX tow_jobs_customer_status
    ON tow_jobs (customer_id, status, scheduled_on);
CREATE INDEX tow_jobs_vessel_status
    ON tow_jobs (vessel_id, status, scheduled_on);
        """,
    ),
    (
        71,
        """
CREATE TABLE dues_rates (
    id INTEGER PRIMARY KEY,
    vessel_class TEXT NOT NULL UNIQUE,
    cents_per_gt_per_day INTEGER NOT NULL CHECK (cents_per_gt_per_day >= 0),
    created_at TEXT NOT NULL
);
CREATE TABLE dues_charges (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    vessel_class TEXT NOT NULL,
    gross_tonnage INTEGER NOT NULL CHECK (gross_tonnage > 0),
    arrived_on TEXT NOT NULL,
    departed_on TEXT,
    status TEXT NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'closed', 'invoiced')),
    amount_cents INTEGER CHECK (amount_cents IS NULL OR amount_cents >= 0),
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (departed_on IS NULL OR departed_on >= arrived_on),
    CHECK (
        (status = 'open' AND departed_on IS NULL
            AND amount_cents IS NULL AND invoice_id IS NULL)
        OR (status = 'closed' AND departed_on IS NOT NULL
            AND amount_cents IS NOT NULL AND invoice_id IS NULL)
        OR (status = 'invoiced' AND departed_on IS NOT NULL
            AND amount_cents IS NOT NULL AND invoice_id IS NOT NULL)
    )
);
CREATE UNIQUE INDEX dues_charges_one_open_per_vessel
    ON dues_charges (vessel_id) WHERE status = 'open';
CREATE INDEX dues_charges_status_arrived
    ON dues_charges (status, arrived_on);
CREATE INDEX dues_charges_customer_status
    ON dues_charges (customer_id, status);
CREATE INDEX dues_charges_class_status
    ON dues_charges (vessel_class, status);
        """,
    ),
    (
        72,
        """
CREATE TABLE salvage_cases (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    incident_on TEXT NOT NULL,
    description TEXT NOT NULL,
    vessel_value_cents INTEGER NOT NULL CHECK (vessel_value_cents >= 0),
    award_bp INTEGER NOT NULL CHECK (award_bp BETWEEN 0 AND 10000),
    status TEXT NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'settled', 'closed')),
    settled_cents INTEGER CHECK (settled_cents IS NULL OR settled_cents >= 0),
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (status != 'open' OR settled_cents IS NULL),
    CHECK (status != 'settled' OR settled_cents IS NOT NULL),
    CHECK (invoice_id IS NULL OR settled_cents IS NOT NULL)
);
CREATE INDEX salvage_cases_status_incident
    ON salvage_cases (status, incident_on);
CREATE INDEX salvage_cases_vessel_status
    ON salvage_cases (vessel_id, status);
CREATE INDEX salvage_cases_customer_status
    ON salvage_cases (customer_id, status);
        """,
    ),
    (
        73,
        """
CREATE TABLE antifouling_jobs (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    scheduled_on TEXT NOT NULL,
    coats INTEGER NOT NULL CHECK (coats > 0),
    paint_litres_x10 INTEGER NOT NULL CHECK (paint_litres_x10 > 0),
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'done', 'cancelled')),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (invoice_id IS NULL OR status = 'done')
);
CREATE INDEX antifouling_jobs_status_date
    ON antifouling_jobs (status, scheduled_on);
CREATE INDEX antifouling_jobs_vessel_date
    ON antifouling_jobs (vessel_id, scheduled_on);
CREATE INDEX antifouling_jobs_customer_status
    ON antifouling_jobs (customer_id, status);
        """,
    ),
    (
        74,
        """
CREATE TABLE carpentry_jobs (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    description TEXT NOT NULL,
    scheduled_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'done', 'cancelled')),
    labour_cents INTEGER NOT NULL CHECK (labour_cents >= 0),
    materials_cents INTEGER NOT NULL DEFAULT 0
        CHECK (materials_cents >= 0),
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (invoice_id IS NULL OR status = 'done')
);
CREATE INDEX carpentry_jobs_status_date
    ON carpentry_jobs (status, scheduled_on);
CREATE INDEX carpentry_jobs_vessel_date
    ON carpentry_jobs (vessel_id, scheduled_on);
CREATE INDEX carpentry_jobs_customer_status
    ON carpentry_jobs (customer_id, status);
        """,
    ),
    (
        75,
        """
CREATE TABLE plumbing_jobs (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    kind TEXT NOT NULL
        CHECK (kind IN ('freshwater', 'wastewater', 'bilge', 'seacock')),
    scheduled_on TEXT NOT NULL,
    urgent INTEGER NOT NULL DEFAULT 0 CHECK (urgent IN (0, 1)),
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'done', 'cancelled')),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (invoice_id IS NULL OR status = 'done')
);
CREATE INDEX plumbing_jobs_status_date
    ON plumbing_jobs (status, scheduled_on);
CREATE INDEX plumbing_jobs_vessel_date
    ON plumbing_jobs (vessel_id, scheduled_on);
CREATE INDEX plumbing_jobs_customer_status
    ON plumbing_jobs (customer_id, status);
CREATE INDEX plumbing_jobs_kind_status
    ON plumbing_jobs (kind, status);
        """,
    ),
    (
        76,
        """
CREATE TABLE upholstery_jobs (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    vessel_id INTEGER REFERENCES vessels(id),
    item TEXT NOT NULL,
    fabric TEXT NOT NULL,
    received_on TEXT NOT NULL,
    promised_on TEXT,
    status TEXT NOT NULL DEFAULT 'received'
        CHECK (status IN ('received', 'in_progress', 'ready',
                          'collected', 'cancelled')),
    quote_cents INTEGER NOT NULL CHECK (quote_cents >= 0),
    final_cents INTEGER CHECK (final_cents IS NULL OR final_cents >= 0),
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (promised_on IS NULL OR promised_on >= received_on),
    CHECK ((status IN ('ready', 'collected')) = (final_cents IS NOT NULL)),
    CHECK (invoice_id IS NULL OR status IN ('ready', 'collected'))
);
CREATE INDEX upholstery_jobs_customer_status
    ON upholstery_jobs (customer_id, status);
CREATE INDEX upholstery_jobs_status_promised
    ON upholstery_jobs (status, promised_on);
        """,
    ),
    (
        77,
        """
CREATE TABLE shuttle_runs (
    id INTEGER PRIMARY KEY,
    route TEXT NOT NULL,
    departs_at TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'departed', 'cancelled', 'completed')),
    created_at TEXT NOT NULL
);
CREATE TABLE shuttle_bookings (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES shuttle_runs(id),
    customer_id INTEGER REFERENCES customers(id),
    passenger_name TEXT NOT NULL,
    seats INTEGER NOT NULL CHECK (seats > 0),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'boarded', 'cancelled')),
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX shuttle_runs_route_departure
    ON shuttle_runs (route, departs_at) WHERE status != 'cancelled';
CREATE INDEX shuttle_runs_status_departure
    ON shuttle_runs (status, departs_at);
CREATE INDEX shuttle_bookings_run_status
    ON shuttle_bookings (run_id, status);
CREATE INDEX shuttle_bookings_customer
    ON shuttle_bookings (customer_id, status);
        """,
    ),
    (
        78,
        """
CREATE TABLE bikes (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL CHECK (kind IN ('city', 'mountain', 'electric')),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'hired', 'maintenance', 'retired')),
    created_at TEXT NOT NULL
);
CREATE TABLE bike_hires (
    id INTEGER PRIMARY KEY,
    bike_id INTEGER NOT NULL REFERENCES bikes(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    hired_at TEXT NOT NULL,
    returned_at TEXT,
    status TEXT NOT NULL DEFAULT 'out'
        CHECK (status IN ('out', 'returned', 'lost')),
    charge_cents INTEGER CHECK (charge_cents IS NULL OR charge_cents >= 0),
    created_at TEXT NOT NULL,
    CHECK ((status = 'returned') = (returned_at IS NOT NULL)),
    CHECK ((status = 'returned') = (charge_cents IS NOT NULL)),
    CHECK (returned_at IS NULL OR returned_at >= hired_at)
);
CREATE UNIQUE INDEX bike_hires_one_out_per_bike
    ON bike_hires (bike_id) WHERE status = 'out';
CREATE INDEX bike_hires_status_hired
    ON bike_hires (status, hired_at);
CREATE INDEX bike_hires_customer_status
    ON bike_hires (customer_id, status, hired_at);
CREATE INDEX bikes_status_kind
    ON bikes (status, kind);
        """,
    ),
    (
        79,
        """
CREATE TABLE kayaks (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    seats INTEGER NOT NULL CHECK (seats BETWEEN 1 AND 3),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'hired', 'maintenance', 'retired')),
    created_at TEXT NOT NULL
);
CREATE TABLE kayak_hires (
    id INTEGER PRIMARY KEY,
    kayak_id INTEGER NOT NULL REFERENCES kayaks(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    hired_at TEXT NOT NULL,
    returned_at TEXT,
    status TEXT NOT NULL DEFAULT 'out'
        CHECK (status IN ('out', 'returned', 'lost')),
    charge_cents INTEGER CHECK (charge_cents IS NULL OR charge_cents >= 0),
    created_at TEXT NOT NULL,
    CHECK ((status = 'returned') = (returned_at IS NOT NULL)),
    CHECK (returned_at IS NULL OR returned_at >= hired_at),
    CHECK ((status = 'returned') = (charge_cents IS NOT NULL))
);
CREATE UNIQUE INDEX kayak_hires_one_out_per_kayak
    ON kayak_hires (kayak_id) WHERE status = 'out';
CREATE INDEX kayak_hires_status_hired
    ON kayak_hires (status, hired_at);
CREATE INDEX kayak_hires_customer_status
    ON kayak_hires (customer_id, status, hired_at);
        """,
    ),
)
