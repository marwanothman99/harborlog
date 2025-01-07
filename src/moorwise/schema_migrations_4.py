"""Append-only migrations 50-65.

Never edit a shipped migration; add the next one to the last chunk
module (or a new chunk) and keep versions contiguous from 1.
"""

from __future__ import annotations

MIGRATIONS_4: tuple[tuple[int, str], ...] = (
    (
        50,
        """
CREATE TABLE patrol_routes (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    checkpoints_count INTEGER NOT NULL CHECK (checkpoints_count > 0),
    created_at TEXT NOT NULL
);
CREATE TABLE patrols (
    id INTEGER PRIMARY KEY,
    route_id INTEGER NOT NULL REFERENCES patrol_routes(id),
    staff_id INTEGER NOT NULL REFERENCES staff(id),
    started_at TEXT NOT NULL,
    ended_at TEXT,
    status TEXT NOT NULL DEFAULT 'in_progress'
        CHECK (status IN ('in_progress', 'completed', 'abandoned')),
    created_at TEXT NOT NULL,
    CHECK ((status = 'in_progress') = (ended_at IS NULL)),
    CHECK (ended_at IS NULL OR ended_at >= started_at)
);
CREATE TABLE patrol_checks (
    id INTEGER PRIMARY KEY,
    patrol_id INTEGER NOT NULL REFERENCES patrols(id),
    checkpoint TEXT NOT NULL,
    checked_at TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE (patrol_id, checkpoint)
);
CREATE UNIQUE INDEX patrols_one_in_progress_per_staff
    ON patrols (staff_id) WHERE status = 'in_progress';
CREATE INDEX patrols_route_status
    ON patrols (route_id, status, started_at);
CREATE INDEX patrols_staff_status
    ON patrols (staff_id, status, started_at);
CREATE INDEX patrol_checks_patrol_time
    ON patrol_checks (patrol_id, checked_at, id);
        """,
    ),
    (
        51,
        """
CREATE TABLE products (
    id INTEGER PRIMARY KEY,
    sku TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    stock INTEGER NOT NULL DEFAULT 0 CHECK (stock >= 0),
    reorder_level INTEGER NOT NULL DEFAULT 0 CHECK (reorder_level >= 0),
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'discontinued')),
    created_at TEXT NOT NULL
);
CREATE TABLE sales (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER REFERENCES customers(id),
    sold_on TEXT NOT NULL,
    total_cents INTEGER NOT NULL CHECK (total_cents >= 0),
    status TEXT NOT NULL DEFAULT 'completed'
        CHECK (status IN ('completed', 'refunded')),
    created_at TEXT NOT NULL
);
CREATE TABLE sale_lines (
    id INTEGER PRIMARY KEY,
    sale_id INTEGER NOT NULL REFERENCES sales(id),
    product_id INTEGER NOT NULL REFERENCES products(id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_cents INTEGER NOT NULL CHECK (unit_cents >= 0),
    created_at TEXT NOT NULL
);
CREATE INDEX products_status_stock
    ON products (status, stock);
CREATE INDEX sales_sold_on
    ON sales (sold_on, status);
CREATE INDEX sale_lines_sale
    ON sale_lines (sale_id, id);
CREATE INDEX sale_lines_product
    ON sale_lines (product_id, sale_id);
        """,
    ),
    (
        52,
        """
CREATE TABLE machines (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('washer', 'dryer')),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    cycle_minutes INTEGER NOT NULL CHECK (cycle_minutes > 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'retired')),
    created_at TEXT NOT NULL
);
CREATE TABLE laundry_cycles (
    id INTEGER PRIMARY KEY,
    machine_id INTEGER NOT NULL REFERENCES machines(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    started_at TEXT NOT NULL,
    ends_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'running'
        CHECK (status IN ('running', 'done', 'cancelled')),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (ends_at > started_at)
);
CREATE INDEX laundry_cycles_machine_window
    ON laundry_cycles (machine_id, status, started_at, ends_at);
CREATE INDEX laundry_cycles_customer_status
    ON laundry_cycles (customer_id, status, invoiced_invoice_id);
        """,
    ),
    (
        53,
        """
CREATE TABLE fuel_prices (
    id INTEGER PRIMARY KEY,
    fuel_type TEXT NOT NULL CHECK (fuel_type IN ('diesel', 'petrol')),
    price_cents_per_litre INTEGER NOT NULL CHECK (price_cents_per_litre > 0),
    effective_on TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (fuel_type, effective_on)
);
CREATE INDEX fuel_prices_type_effective
    ON fuel_prices (fuel_type, effective_on);
        """,
    ),
    (
        54,
        """
CREATE TABLE tide_events (
    id INTEGER PRIMARY KEY,
    event_at TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL CHECK (kind IN ('high', 'low')),
    height_cm INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX tide_events_kind_time
    ON tide_events (kind, event_at);
        """,
    ),
    (
        55,
        """
CREATE TABLE budgets (
    id INTEGER PRIMARY KEY,
    category TEXT NOT NULL,
    month TEXT NOT NULL,
    budgeted_cents INTEGER NOT NULL CHECK (budgeted_cents >= 0),
    created_at TEXT NOT NULL,
    UNIQUE (category, month)
);
CREATE TABLE expenses (
    id INTEGER PRIMARY KEY,
    category TEXT NOT NULL,
    spent_on TEXT NOT NULL,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    description TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX budgets_month_category
    ON budgets (month, category);
CREATE INDEX expenses_spent_category
    ON expenses (spent_on, category);
CREATE INDEX expenses_category_spent
    ON expenses (category, spent_on);
        """,
    ),
    (
        56,
        """
CREATE TABLE assets (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    purchased_on TEXT NOT NULL,
    cost_cents INTEGER NOT NULL CHECK (cost_cents >= 0),
    useful_life_months INTEGER NOT NULL CHECK (useful_life_months > 0),
    salvage_cents INTEGER NOT NULL DEFAULT 0 CHECK (salvage_cents >= 0),
    status TEXT NOT NULL DEFAULT 'in_service'
        CHECK (status IN ('in_service', 'disposed')),
    disposed_on TEXT,
    created_at TEXT NOT NULL,
    CHECK (salvage_cents <= cost_cents),
    CHECK ((status = 'disposed') = (disposed_on IS NOT NULL)),
    CHECK (disposed_on IS NULL OR disposed_on >= purchased_on)
);
CREATE INDEX assets_status_category
    ON assets (status, category);
CREATE INDEX assets_purchased_on
    ON assets (purchased_on);
        """,
    ),
    (
        57,
        """
CREATE TABLE dredging_projects (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    area TEXT NOT NULL,
    planned_volume_m3 INTEGER NOT NULL CHECK (planned_volume_m3 > 0),
    removed_volume_m3 INTEGER NOT NULL DEFAULT 0
        CHECK (removed_volume_m3 >= 0),
    budget_cents INTEGER NOT NULL CHECK (budget_cents >= 0),
    spent_cents INTEGER NOT NULL DEFAULT 0 CHECK (spent_cents >= 0),
    status TEXT NOT NULL DEFAULT 'planned'
        CHECK (status IN ('planned', 'in_progress', 'completed', 'cancelled')),
    starts_on TEXT NOT NULL,
    ends_on TEXT,
    created_at TEXT NOT NULL,
    CHECK (ends_on IS NULL OR ends_on >= starts_on)
);
CREATE TABLE dredging_logs (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES dredging_projects(id),
    logged_on TEXT NOT NULL,
    volume_m3 INTEGER NOT NULL CHECK (volume_m3 > 0),
    cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
    created_at TEXT NOT NULL
);
CREATE INDEX dredging_projects_status
    ON dredging_projects (status, starts_on);
CREATE INDEX dredging_logs_project_date
    ON dredging_logs (project_id, logged_on, id);
        """,
    ),
    (
        58,
        """
CREATE TABLE water_samples (
    id INTEGER PRIMARY KEY,
    sampled_at TEXT NOT NULL,
    location TEXT NOT NULL,
    ph_x100 INTEGER NOT NULL CHECK (ph_x100 BETWEEN 0 AND 1400),
    dissolved_oxygen_x10 INTEGER NOT NULL CHECK (dissolved_oxygen_x10 >= 0),
    turbidity_ntu_x10 INTEGER NOT NULL CHECK (turbidity_ntu_x10 >= 0),
    ecoli_cfu INTEGER NOT NULL CHECK (ecoli_cfu >= 0),
    temperature_c_x10 INTEGER NOT NULL
        CHECK (temperature_c_x10 BETWEEN -600 AND 600),
    created_at TEXT NOT NULL
);
CREATE INDEX water_samples_sampled_at
    ON water_samples (sampled_at);
CREATE INDEX water_samples_location_sampled
    ON water_samples (location, sampled_at);
        """,
    ),
    (
        59,
        """
CREATE TABLE carts (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'in_use', 'maintenance', 'retired')),
    created_at TEXT NOT NULL
);
CREATE TABLE cart_checkouts (
    id INTEGER PRIMARY KEY,
    cart_id INTEGER NOT NULL REFERENCES carts(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    checked_out_at TEXT NOT NULL,
    returned_at TEXT,
    status TEXT NOT NULL DEFAULT 'out'
        CHECK (status IN ('out', 'returned', 'lost')),
    created_at TEXT NOT NULL,
    CHECK ((status = 'returned') = (returned_at IS NOT NULL)),
    CHECK (returned_at IS NULL OR returned_at >= checked_out_at)
);
CREATE UNIQUE INDEX cart_checkouts_one_out_per_cart
    ON cart_checkouts (cart_id) WHERE status = 'out';
CREATE INDEX cart_checkouts_status_out
    ON cart_checkouts (status, checked_out_at);
CREATE INDEX cart_checkouts_customer_status
    ON cart_checkouts (customer_id, status, checked_out_at);
        """,
    ),
    (
        60,
        """
CREATE TABLE ferry_routes (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    fare_cents INTEGER NOT NULL CHECK (fare_cents >= 0),
    created_at TEXT NOT NULL
);
CREATE TABLE ferry_trips (
    id INTEGER PRIMARY KEY,
    route_id INTEGER NOT NULL REFERENCES ferry_routes(id),
    departs_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'departed', 'cancelled', 'completed')),
    created_at TEXT NOT NULL,
    UNIQUE (route_id, departs_at)
);
CREATE TABLE ferry_tickets (
    id INTEGER PRIMARY KEY,
    trip_id INTEGER NOT NULL REFERENCES ferry_trips(id),
    customer_id INTEGER REFERENCES customers(id),
    passenger_name TEXT NOT NULL,
    seats INTEGER NOT NULL CHECK (seats > 0),
    fare_cents INTEGER NOT NULL CHECK (fare_cents >= 0),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'boarded', 'cancelled')),
    created_at TEXT NOT NULL
);
CREATE INDEX ferry_trips_route_time
    ON ferry_trips (route_id, status, departs_at);
CREATE INDEX ferry_tickets_trip_status
    ON ferry_tickets (trip_id, status);
CREATE INDEX ferry_tickets_customer
    ON ferry_tickets (customer_id, status);
        """,
    ),
    (
        61,
        """
CREATE TABLE dive_jobs (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    kind TEXT NOT NULL
        CHECK (kind IN ('hull_clean', 'propeller', 'anode', 'inspection')),
    scheduled_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'done', 'cancelled')),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (invoice_id IS NULL OR status = 'done')
);
CREATE INDEX dive_jobs_status_date
    ON dive_jobs (status, scheduled_on);
CREATE INDEX dive_jobs_vessel_date
    ON dive_jobs (vessel_id, scheduled_on);
CREATE INDEX dive_jobs_customer_status
    ON dive_jobs (customer_id, status);
CREATE INDEX dive_jobs_kind_status
    ON dive_jobs (kind, status);
        """,
    ),
    (
        62,
        """
CREATE TABLE sail_jobs (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    vessel_id INTEGER REFERENCES vessels(id),
    sail_type TEXT NOT NULL
        CHECK (sail_type IN ('mainsail', 'genoa', 'jib', 'spinnaker',
                             'mizzen', 'staysail', 'other')),
    description TEXT NOT NULL DEFAULT '',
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
CREATE INDEX sail_jobs_customer_status
    ON sail_jobs (customer_id, status);
CREATE INDEX sail_jobs_status_promised
    ON sail_jobs (status, promised_on);
        """,
    ),
    (
        63,
        """
CREATE TABLE transport_jobs (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    distance_km INTEGER NOT NULL CHECK (distance_km > 0),
    scheduled_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'in_transit', 'delivered', 'cancelled')),
    rate_cents_per_km INTEGER NOT NULL CHECK (rate_cents_per_km >= 0),
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (invoice_id IS NULL OR status = 'delivered')
);
CREATE INDEX transport_jobs_status_scheduled
    ON transport_jobs (status, scheduled_on);
CREATE INDEX transport_jobs_customer_status
    ON transport_jobs (customer_id, status, scheduled_on);
CREATE INDEX transport_jobs_vessel_status
    ON transport_jobs (vessel_id, status, scheduled_on);
        """,
    ),
    (
        64,
        """
CREATE TABLE wifi_plans (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    days INTEGER NOT NULL CHECK (days > 0),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    data_mb INTEGER NOT NULL CHECK (data_mb > 0),
    created_at TEXT NOT NULL
);
CREATE TABLE wifi_vouchers (
    id INTEGER PRIMARY KEY,
    plan_id INTEGER NOT NULL REFERENCES wifi_plans(id),
    code TEXT NOT NULL UNIQUE,
    customer_id INTEGER REFERENCES customers(id),
    issued_on TEXT NOT NULL,
    expires_on TEXT NOT NULL,
    data_used_mb INTEGER NOT NULL DEFAULT 0 CHECK (data_used_mb >= 0),
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'expired', 'revoked', 'exhausted')),
    created_at TEXT NOT NULL,
    CHECK (expires_on > issued_on)
);
CREATE INDEX wifi_vouchers_plan_status
    ON wifi_vouchers (plan_id, status);
CREATE INDEX wifi_vouchers_customer_status
    ON wifi_vouchers (customer_id, status);
CREATE INDEX wifi_vouchers_status_expires
    ON wifi_vouchers (status, expires_on);
        """,
    ),
    (
        65,
        """
CREATE TABLE engine_jobs (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    kind TEXT NOT NULL
        CHECK (kind IN ('service', 'repair', 'overhaul', 'inspection')),
    scheduled_on TEXT NOT NULL,
    engine_hours INTEGER NOT NULL CHECK (engine_hours >= 0),
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'done', 'cancelled')),
    labour_cents INTEGER NOT NULL CHECK (labour_cents >= 0),
    parts_cents INTEGER NOT NULL CHECK (parts_cents >= 0),
    invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (invoice_id IS NULL OR status = 'done')
);
CREATE INDEX engine_jobs_status_date
    ON engine_jobs (status, scheduled_on);
CREATE INDEX engine_jobs_vessel_date
    ON engine_jobs (vessel_id, scheduled_on);
CREATE INDEX engine_jobs_customer_status
    ON engine_jobs (customer_id, status);
CREATE INDEX engine_jobs_kind_status
    ON engine_jobs (kind, status);
        """,
    ),
)
