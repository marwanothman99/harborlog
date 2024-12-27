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
    (
        7,
        """
CREATE TABLE fuel_tanks (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    fuel_type TEXT NOT NULL CHECK (fuel_type IN ('diesel', 'petrol')),
    capacity_litres INTEGER NOT NULL CHECK (capacity_litres > 0),
    level_litres INTEGER NOT NULL CHECK (level_litres >= 0),
    reorder_litres INTEGER NOT NULL CHECK (reorder_litres >= 0),
    created_at TEXT NOT NULL
);
CREATE TABLE fuel_deliveries (
    id INTEGER PRIMARY KEY,
    tank_id INTEGER NOT NULL REFERENCES fuel_tanks(id),
    litres INTEGER NOT NULL CHECK (litres > 0),
    unit_cost_cents INTEGER NOT NULL CHECK (unit_cost_cents >= 0),
    supplier TEXT NOT NULL,
    delivered_on TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE fuel_sales (
    id INTEGER PRIMARY KEY,
    tank_id INTEGER NOT NULL REFERENCES fuel_tanks(id),
    vessel_id INTEGER REFERENCES vessels(id),
    litres INTEGER NOT NULL CHECK (litres > 0),
    unit_cents INTEGER NOT NULL CHECK (unit_cents >= 0),
    total_cents INTEGER NOT NULL CHECK (total_cents >= 0),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    sold_on TEXT NOT NULL,
    created_at TEXT NOT NULL
);
        """,
    ),
    (
        8,
        """
CREATE TABLE yard_spaces (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    length_cm INTEGER NOT NULL CHECK (length_cm > 0),
    beam_cm INTEGER NOT NULL CHECK (beam_cm > 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL
);
CREATE TABLE haul_outs (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    space_id INTEGER NOT NULL REFERENCES yard_spaces(id),
    lift_on TEXT NOT NULL,
    launch_on TEXT,
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'in_yard', 'launched', 'cancelled')),
    daily_cents INTEGER NOT NULL CHECK (daily_cents >= 0),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (launch_on IS NULL OR launch_on > lift_on)
);
CREATE INDEX haul_outs_space_status
    ON haul_outs (space_id, status, lift_on);
        """,
    ),
    (
        9,
        """
CREATE TABLE staff (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    role TEXT NOT NULL CHECK (role IN
        ('dockhand', 'mechanic', 'fuel_attendant', 'manager', 'cleaner')),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'inactive')),
    created_at TEXT NOT NULL
);
CREATE TABLE shifts (
    id INTEGER PRIMARY KEY,
    staff_id INTEGER NOT NULL REFERENCES staff(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'completed', 'cancelled')),
    created_at TEXT NOT NULL,
    CHECK (ends_at > starts_at)
);
CREATE INDEX shifts_staff_time ON shifts (staff_id, starts_at);
        """,
    ),
    (
        10,
        """
        ALTER TABLE meter_readings
            ADD COLUMN invoiced_invoice_id INTEGER REFERENCES invoices(id);
        """,
    ),
    (
        11,
        """
CREATE TABLE venues (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL
);
CREATE TABLE event_bookings (
    id INTEGER PRIMARY KEY,
    venue_id INTEGER NOT NULL REFERENCES venues(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    title TEXT NOT NULL,
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL,
    guests INTEGER NOT NULL CHECK (guests > 0),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (ends_at > starts_at)
);
CREATE INDEX event_bookings_venue_time
    ON event_bookings (venue_id, status, starts_at);
        """,
    ),
    (
        12,
        """
CREATE TABLE access_passes (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    holder_name TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('guest', 'vehicle')),
    plate TEXT NOT NULL DEFAULT '',
    valid_from TEXT NOT NULL,
    valid_to TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'revoked')),
    created_at TEXT NOT NULL,
    CHECK (valid_to >= valid_from)
);
CREATE INDEX access_passes_customer_window
    ON access_passes (customer_id, status, valid_from, valid_to);
CREATE INDEX access_passes_plate_window
    ON access_passes (plate, status, valid_from, valid_to);
        """,
    ),
    (
        13,
        """
CREATE TABLE seasonal_rates (
    id INTEGER PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL,
    multiplier_basis_points INTEGER NOT NULL
        CHECK (multiplier_basis_points BETWEEN 1 AND 50000),
    created_at TEXT NOT NULL,
    CHECK (ends_on > starts_on)
);
        """,
    ),
    (
        14,
        """
CREATE TABLE lockers (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('locker', 'dinghy_rack', 'trailer_bay')),
    size_label TEXT NOT NULL,
    monthly_cents INTEGER NOT NULL CHECK (monthly_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL
);
CREATE TABLE locker_rentals (
    id INTEGER PRIMARY KEY,
    locker_id INTEGER NOT NULL REFERENCES lockers(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'ended', 'cancelled')),
    monthly_cents INTEGER NOT NULL CHECK (monthly_cents >= 0),
    invoiced_months INTEGER NOT NULL DEFAULT 0 CHECK (invoiced_months >= 0),
    created_at TEXT NOT NULL,
    CHECK (ends_on > starts_on)
);
CREATE INDEX locker_rentals_locker_window
    ON locker_rentals (locker_id, status, starts_on, ends_on);
        """,
    ),
    (
        15,
        """
CREATE TABLE service_bookings (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN
        ('pump_out', 'laundry', 'battery_charge', 'crane_lift')),
    vessel_id INTEGER REFERENCES vessels(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    scheduled_at TEXT NOT NULL,
    units INTEGER NOT NULL CHECK (units > 0),
    unit_cents INTEGER NOT NULL CHECK (unit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'done', 'cancelled')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL
);
CREATE INDEX service_bookings_kind_time
    ON service_bookings (kind, status, scheduled_at);
        """,
    ),
    (
        16,
        """
CREATE TABLE moorings (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    max_length_cm INTEGER NOT NULL CHECK (max_length_cm > 0),
    max_weight_kg INTEGER NOT NULL CHECK (max_weight_kg > 0),
    nightly_cents INTEGER NOT NULL CHECK (nightly_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    last_inspected_on TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE mooring_stays (
    id INTEGER PRIMARY KEY,
    mooring_id INTEGER NOT NULL REFERENCES moorings(id),
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'occupied', 'completed', 'cancelled')),
    quoted_cents INTEGER NOT NULL CHECK (quoted_cents >= 0),
    created_at TEXT NOT NULL,
    CHECK (ends_on > starts_on)
);
CREATE INDEX mooring_stays_mooring_time
    ON mooring_stays (mooring_id, status, starts_on);
        """,
    ),
    (
        17,
        """
CREATE TABLE credit_notes (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    invoice_id INTEGER REFERENCES invoices(id),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'applied', 'void')),
    applied_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL
);
CREATE INDEX credit_notes_customer_status
    ON credit_notes (customer_id, status);
        """,
    ),
    (
        18,
        """
CREATE TABLE winter_spaces (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    max_length_cm INTEGER NOT NULL CHECK (max_length_cm > 0),
    max_beam_cm INTEGER NOT NULL CHECK (max_beam_cm > 0),
    monthly_cents INTEGER NOT NULL CHECK (monthly_cents >= 0),
    indoor INTEGER NOT NULL DEFAULT 0 CHECK (indoor IN (0, 1)),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL
);
CREATE TABLE winter_bookings (
    id INTEGER PRIMARY KEY,
    space_id INTEGER NOT NULL REFERENCES winter_spaces(id),
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'stored', 'launched', 'cancelled')),
    monthly_cents INTEGER NOT NULL CHECK (monthly_cents >= 0),
    invoiced_months INTEGER NOT NULL DEFAULT 0 CHECK (invoiced_months >= 0),
    created_at TEXT NOT NULL,
    CHECK (ends_on > starts_on)
);
CREATE INDEX winter_bookings_space_window
    ON winter_bookings (space_id, status, starts_on, ends_on);
        """,
    ),
    (
        19,
        """
CREATE TABLE regattas (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    race_date TEXT NOT NULL,
    entry_fee_cents INTEGER NOT NULL CHECK (entry_fee_cents >= 0),
    max_entries INTEGER NOT NULL CHECK (max_entries > 0),
    status TEXT NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'closed', 'finished', 'cancelled')),
    created_at TEXT NOT NULL
);
CREATE TABLE regatta_entries (
    id INTEGER PRIMARY KEY,
    regatta_id INTEGER NOT NULL REFERENCES regattas(id),
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    sail_number TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'entered'
        CHECK (status IN ('entered', 'withdrawn', 'finished', 'dnf')),
    finish_seconds INTEGER CHECK (finish_seconds IS NULL OR finish_seconds > 0),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    UNIQUE (regatta_id, sail_number)
);
CREATE INDEX regatta_entries_regatta_status
    ON regatta_entries (regatta_id, status);
        """,
    ),
    (
        20,
        """
CREATE TABLE deposits (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    source TEXT NOT NULL CHECK (source IN ('contract', 'reservation', 'other')),
    source_id INTEGER NOT NULL DEFAULT 0 CHECK (source_id >= 0),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    status TEXT NOT NULL DEFAULT 'held'
        CHECK (status IN ('held', 'partially_returned', 'returned', 'forfeited')),
    returned_cents INTEGER NOT NULL DEFAULT 0 CHECK (returned_cents >= 0),
    forfeited_cents INTEGER NOT NULL DEFAULT 0 CHECK (forfeited_cents >= 0),
    applied_cents INTEGER NOT NULL DEFAULT 0 CHECK (applied_cents >= 0),
    created_at TEXT NOT NULL,
    CHECK (returned_cents + forfeited_cents + applied_cents <= amount_cents)
);
CREATE INDEX deposits_customer_status
    ON deposits (customer_id, status);
        """,
    ),
    (
        21,
        """
CREATE TABLE dunning_notices (
    id INTEGER PRIMARY KEY,
    invoice_id INTEGER NOT NULL REFERENCES invoices(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    stage INTEGER NOT NULL CHECK (stage BETWEEN 1 AND 3),
    sent_on TEXT NOT NULL,
    balance_cents INTEGER NOT NULL CHECK (balance_cents >= 0),
    created_at TEXT NOT NULL,
    UNIQUE (invoice_id, stage)
);
CREATE INDEX dunning_notices_customer
    ON dunning_notices (customer_id, sent_on);
        """,
    ),
    (
        22,
        """
CREATE TABLE stack_slots (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    level INTEGER NOT NULL CHECK (level >= 1),
    max_length_cm INTEGER NOT NULL CHECK (max_length_cm > 0),
    max_weight_kg INTEGER NOT NULL CHECK (max_weight_kg > 0),
    monthly_cents INTEGER NOT NULL CHECK (monthly_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL
);
CREATE TABLE stack_bookings (
    id INTEGER PRIMARY KEY,
    slot_id INTEGER NOT NULL REFERENCES stack_slots(id),
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    vessel_weight_kg INTEGER NOT NULL CHECK (vessel_weight_kg > 0),
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'stored', 'launched', 'cancelled')),
    monthly_cents INTEGER NOT NULL CHECK (monthly_cents >= 0),
    invoiced_months INTEGER NOT NULL DEFAULT 0 CHECK (invoiced_months >= 0),
    created_at TEXT NOT NULL,
    CHECK (ends_on > starts_on)
);
CREATE TABLE stack_moves (
    id INTEGER PRIMARY KEY,
    booking_id INTEGER NOT NULL REFERENCES stack_bookings(id),
    moved_at TEXT NOT NULL,
    direction TEXT NOT NULL CHECK (direction IN ('in', 'out')),
    created_at TEXT NOT NULL
);
CREATE INDEX stack_bookings_slot_window
    ON stack_bookings (slot_id, status, starts_on, ends_on);
CREATE INDEX stack_moves_booking_time
    ON stack_moves (booking_id, moved_at);
        """,
    ),
    (
        23,
        """
CREATE TABLE documents (
    id INTEGER PRIMARY KEY,
    owner_kind TEXT NOT NULL CHECK (owner_kind IN ('customer', 'vessel')),
    owner_id INTEGER NOT NULL CHECK (owner_id > 0),
    doc_kind TEXT NOT NULL CHECK (doc_kind IN
        ('insurance', 'registration', 'survey', 'license', 'other')),
    reference TEXT NOT NULL,
    issued_on TEXT NOT NULL,
    expires_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'superseded', 'void')),
    created_at TEXT NOT NULL,
    CHECK (expires_on > issued_on)
);
CREATE INDEX documents_owner
    ON documents (owner_kind, owner_id, doc_kind, status);
CREATE INDEX documents_expiry
    ON documents (status, expires_on);
        """,
    ),
    (
        24,
        """
CREATE TABLE credit_limits (
    customer_id INTEGER PRIMARY KEY REFERENCES customers(id),
    limit_cents INTEGER CHECK (limit_cents IS NULL OR limit_cents >= 0),
    hold INTEGER NOT NULL DEFAULT 0 CHECK (hold IN (0, 1)),
    hold_reason TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);
        """,
    ),
    (
        25,
        """
CREATE TABLE pedestals (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    berth_id INTEGER REFERENCES berths(id),
    amps INTEGER NOT NULL CHECK (amps IN (16, 32, 63)),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL
);
CREATE TABLE pedestal_assignments (
    id INTEGER PRIMARY KEY,
    pedestal_id INTEGER NOT NULL REFERENCES pedestals(id),
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL,
    daily_cents INTEGER NOT NULL CHECK (daily_cents >= 0),
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'ended', 'cancelled')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (ends_on > starts_on)
);
CREATE INDEX pedestal_assignments_pedestal_window
    ON pedestal_assignments (pedestal_id, status, starts_on, ends_on);
        """,
    ),
    (
        26,
        """
CREATE TABLE listings (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    seller_customer_id INTEGER NOT NULL REFERENCES customers(id),
    asking_cents INTEGER NOT NULL CHECK (asking_cents > 0),
    commission_bp INTEGER NOT NULL CHECK (commission_bp BETWEEN 0 AND 2000),
    status TEXT NOT NULL DEFAULT 'listed'
        CHECK (status IN ('listed', 'under_offer', 'sold', 'withdrawn')),
    listed_on TEXT NOT NULL,
    sale_cents INTEGER CHECK (sale_cents IS NULL OR sale_cents > 0),
    commission_cents INTEGER CHECK (commission_cents IS NULL OR commission_cents >= 0),
    commission_invoice_id INTEGER REFERENCES invoices(id),
    sold_on TEXT,
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX listings_one_open_per_vessel
    ON listings (vessel_id) WHERE status IN ('listed', 'under_offer');
CREATE TABLE offers (
    id INTEGER PRIMARY KEY,
    listing_id INTEGER NOT NULL REFERENCES listings(id),
    buyer_customer_id INTEGER NOT NULL REFERENCES customers(id),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'accepted', 'rejected', 'withdrawn')),
    offered_on TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX offers_listing_status
    ON offers (listing_id, status);
        """,
    ),
    (
        27,
        """
CREATE TABLE plans (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    name TEXT NOT NULL,
    interval_days INTEGER NOT NULL CHECK (interval_days > 0),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    starts_on TEXT NOT NULL,
    next_due_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'paused', 'cancelled')),
    created_at TEXT NOT NULL
);
CREATE TABLE plan_visits (
    id INTEGER PRIMARY KEY,
    plan_id INTEGER NOT NULL REFERENCES plans(id),
    due_on TEXT NOT NULL,
    completed_on TEXT,
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'done', 'skipped')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    UNIQUE (plan_id, due_on)
);
CREATE INDEX plan_visits_status_due
    ON plan_visits (status, due_on);
        """,
    ),
    (
        28,
        """
CREATE TABLE waste_containers (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    waste_kind TEXT NOT NULL CHECK (waste_kind IN
        ('oil', 'fuel', 'paint', 'battery', 'sewage', 'general')),
    capacity_litres INTEGER NOT NULL CHECK (capacity_litres > 0),
    level_litres INTEGER NOT NULL DEFAULT 0 CHECK (level_litres >= 0),
    status TEXT NOT NULL DEFAULT 'in_service'
        CHECK (status IN ('in_service', 'full', 'removed')),
    created_at TEXT NOT NULL,
    CHECK (level_litres <= capacity_litres)
);
CREATE TABLE waste_deposits (
    id INTEGER PRIMARY KEY,
    container_id INTEGER NOT NULL REFERENCES waste_containers(id),
    vessel_id INTEGER REFERENCES vessels(id),
    litres INTEGER NOT NULL CHECK (litres > 0),
    deposited_on TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX waste_deposits_container_date
    ON waste_deposits (container_id, deposited_on);
CREATE TABLE waste_collections (
    id INTEGER PRIMARY KEY,
    container_id INTEGER NOT NULL REFERENCES waste_containers(id),
    litres INTEGER NOT NULL CHECK (litres > 0),
    collector TEXT NOT NULL,
    collected_on TEXT NOT NULL,
    manifest_ref TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX waste_collections_container_date
    ON waste_collections (container_id, collected_on);
        """,
    ),
    (
        29,
        """
CREATE TABLE access_keys (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('fob', 'key', 'card')),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'issued', 'lost', 'retired')),
    created_at TEXT NOT NULL
);
CREATE TABLE key_issues (
    id INTEGER PRIMARY KEY,
    key_id INTEGER NOT NULL REFERENCES access_keys(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    issued_on TEXT NOT NULL,
    due_on TEXT NOT NULL,
    returned_on TEXT,
    deposit_cents INTEGER NOT NULL DEFAULT 0 CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'issued'
        CHECK (status IN ('issued', 'returned', 'lost')),
    created_at TEXT NOT NULL,
    CHECK (due_on >= issued_on)
);
CREATE INDEX key_issues_customer_status
    ON key_issues (customer_id, status);
CREATE INDEX key_issues_key_status
    ON key_issues (key_id, status);
        """,
    ),
    (
        30,
        """
CREATE TABLE charter_boats (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL UNIQUE REFERENCES vessels(id),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    max_guests INTEGER NOT NULL CHECK (max_guests > 0),
    captain_required INTEGER NOT NULL DEFAULT 0
        CHECK (captain_required IN (0, 1)),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'retired')),
    created_at TEXT NOT NULL
);
CREATE TABLE charter_bookings (
    id INTEGER PRIMARY KEY,
    boat_id INTEGER NOT NULL REFERENCES charter_boats(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL,
    guests INTEGER NOT NULL CHECK (guests > 0),
    captain_name TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'completed', 'cancelled')),
    quoted_cents INTEGER NOT NULL CHECK (quoted_cents >= 0),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (ends_at > starts_at)
);
CREATE INDEX charter_bookings_boat_time
    ON charter_bookings (boat_id, status, starts_at);
        """,
    ),
    (
        31,
        """
CREATE TABLE sublets (
    id INTEGER PRIMARY KEY,
    contract_id INTEGER NOT NULL REFERENCES contracts(id),
    subtenant_customer_id INTEGER NOT NULL REFERENCES customers(id),
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL,
    monthly_cents INTEGER NOT NULL CHECK (monthly_cents >= 0),
    marina_fee_bp INTEGER NOT NULL DEFAULT 1000
        CHECK (marina_fee_bp BETWEEN 0 AND 5000),
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN
            ('pending', 'approved', 'active', 'ended', 'rejected', 'cancelled')),
    invoiced_months INTEGER NOT NULL DEFAULT 0 CHECK (invoiced_months >= 0),
    invoiced_fee_cents INTEGER NOT NULL DEFAULT 0
        CHECK (invoiced_fee_cents >= 0),
    created_at TEXT NOT NULL,
    CHECK (ends_on > starts_on)
);
CREATE INDEX sublets_contract_window
    ON sublets (contract_id, status, starts_on, ends_on);
        """,
    ),
    (
        32,
        """
CREATE TABLE storm_events (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    forecast_landfall TEXT NOT NULL,
    category INTEGER NOT NULL CHECK (category BETWEEN 0 AND 5),
    status TEXT NOT NULL DEFAULT 'watch'
        CHECK (status IN ('watch', 'warning', 'passed', 'cancelled')),
    created_at TEXT NOT NULL
);
CREATE TABLE storm_actions (
    id INTEGER PRIMARY KEY,
    event_id INTEGER NOT NULL REFERENCES storm_events(id),
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    action TEXT NOT NULL CHECK (action IN
        ('haul_out', 'secure_lines', 'remove_canvas', 'relocate')),
    priority INTEGER NOT NULL CHECK (priority BETWEEN 1 AND 5),
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'done', 'skipped')),
    completed_at TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (event_id, vessel_id, action)
);
CREATE INDEX storm_actions_event_status
    ON storm_actions (event_id, status, priority);
        """,
    ),
    (
        33,
        """
CREATE TABLE membership_tiers (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    annual_cents INTEGER NOT NULL CHECK (annual_cents >= 0),
    discount_bp INTEGER NOT NULL DEFAULT 0
        CHECK (discount_bp BETWEEN 0 AND 5000),
    guest_passes_per_year INTEGER NOT NULL DEFAULT 0
        CHECK (guest_passes_per_year >= 0),
    created_at TEXT NOT NULL
);
CREATE TABLE memberships (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    tier_id INTEGER NOT NULL REFERENCES membership_tiers(id),
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'expired', 'cancelled')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    guest_passes_used INTEGER NOT NULL DEFAULT 0
        CHECK (guest_passes_used >= 0),
    renewals INTEGER NOT NULL DEFAULT 0 CHECK (renewals >= 0),
    created_at TEXT NOT NULL,
    CHECK (ends_on > starts_on)
);
CREATE TABLE membership_invoices (
    id INTEGER PRIMARY KEY,
    membership_id INTEGER NOT NULL REFERENCES memberships(id),
    invoice_id INTEGER REFERENCES invoices(id),
    kind TEXT NOT NULL CHECK (kind IN ('join', 'renewal')),
    amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
    created_at TEXT NOT NULL
);
CREATE INDEX memberships_customer_status
    ON memberships (customer_id, status, starts_on, ends_on);
CREATE INDEX membership_invoices_membership
    ON membership_invoices (membership_id);
        """,
    ),
    (
        34,
        """
CREATE TABLE bank_lines (
    id INTEGER PRIMARY KEY,
    statement_date TEXT NOT NULL,
    description TEXT NOT NULL,
    amount_cents INTEGER NOT NULL CHECK (amount_cents != 0),
    reference TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'unmatched'
        CHECK (status IN ('unmatched', 'matched', 'ignored')),
    payment_id INTEGER REFERENCES payments(id),
    created_at TEXT NOT NULL,
    CHECK ((status = 'matched') = (payment_id IS NOT NULL))
);
CREATE INDEX bank_lines_status_date
    ON bank_lines (status, statement_date, id);
CREATE UNIQUE INDEX bank_lines_payment_unique
    ON bank_lines (payment_id) WHERE payment_id IS NOT NULL;
        """,
    ),
    (
        35,
        """
CREATE TABLE incidents (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN
        ('theft', 'damage', 'safety', 'pollution', 'trespass', 'other')),
    severity TEXT NOT NULL CHECK (severity IN
        ('low', 'medium', 'high', 'critical')),
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    berth_id INTEGER REFERENCES berths(id),
    vessel_id INTEGER REFERENCES vessels(id),
    reported_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'investigating', 'resolved', 'closed')),
    resolution TEXT,
    resolved_at TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE incident_notes (
    id INTEGER PRIMARY KEY,
    incident_id INTEGER NOT NULL REFERENCES incidents(id),
    note TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX incidents_status_severity
    ON incidents (status, severity, reported_at);
CREATE INDEX incident_notes_incident
    ON incident_notes (incident_id, id);
        """,
    ),
    (
        36,
        """
CREATE TABLE tender_spots (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    max_length_cm INTEGER NOT NULL CHECK (max_length_cm > 0),
    monthly_cents INTEGER NOT NULL CHECK (monthly_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL
);
CREATE TABLE tender_assignments (
    id INTEGER PRIMARY KEY,
    spot_id INTEGER NOT NULL REFERENCES tender_spots(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    tender_name TEXT NOT NULL,
    length_cm INTEGER NOT NULL CHECK (length_cm > 0),
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'ended', 'cancelled')),
    monthly_cents INTEGER NOT NULL CHECK (monthly_cents >= 0),
    invoiced_months INTEGER NOT NULL DEFAULT 0 CHECK (invoiced_months >= 0),
    created_at TEXT NOT NULL,
    CHECK (ends_on > starts_on)
);
CREATE INDEX tender_assignments_spot_window
    ON tender_assignments (spot_id, status, starts_on, ends_on);
CREATE INDEX tender_assignments_customer_window
    ON tender_assignments (customer_id, status, starts_on, ends_on);
        """,
    ),
    (
        37,
        """
CREATE TABLE visitors (
    id INTEGER PRIMARY KEY,
    vessel_name TEXT NOT NULL,
    registration TEXT NOT NULL,
    owner_name TEXT NOT NULL,
    length_cm INTEGER NOT NULL CHECK (length_cm > 0),
    beam_cm INTEGER NOT NULL CHECK (beam_cm > 0),
    draft_cm INTEGER NOT NULL CHECK (draft_cm > 0),
    arrived_on TEXT NOT NULL,
    departed_on TEXT,
    berth_id INTEGER REFERENCES berths(id),
    nightly_cents INTEGER NOT NULL CHECK (nightly_cents >= 0),
    status TEXT NOT NULL DEFAULT 'expected'
        CHECK (status IN ('expected', 'arrived', 'departed', 'cancelled')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (departed_on IS NULL OR departed_on > arrived_on)
);
CREATE INDEX visitors_status_arrival
    ON visitors (status, arrived_on);
CREATE INDEX visitors_berth_status
    ON visitors (berth_id, status);
        """,
    ),
    (
        38,
        """
CREATE TABLE actors (
    name TEXT PRIMARY KEY,
    role TEXT NOT NULL CHECK (role IN ('admin', 'operator', 'viewer')),
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    created_at TEXT NOT NULL
);
CREATE TABLE actor_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE INDEX actors_role_active
    ON actors (role, active);
        """,
    ),
    (
        39,
        """
CREATE TABLE surveys (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    surveyor TEXT NOT NULL,
    surveyed_on TEXT NOT NULL,
    overall_rating INTEGER NOT NULL CHECK (overall_rating BETWEEN 1 AND 5),
    status TEXT NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft', 'final')),
    created_at TEXT NOT NULL
);
CREATE TABLE survey_findings (
    id INTEGER PRIMARY KEY,
    survey_id INTEGER NOT NULL REFERENCES surveys(id),
    area TEXT NOT NULL CHECK (area IN
        ('hull', 'rigging', 'engine', 'electrical', 'safety', 'interior')),
    severity TEXT NOT NULL CHECK (severity IN
        ('ok', 'minor', 'major', 'critical')),
    note TEXT NOT NULL,
    estimated_cents INTEGER NOT NULL DEFAULT 0
        CHECK (estimated_cents >= 0),
    created_at TEXT NOT NULL
);
CREATE INDEX surveys_vessel_status
    ON surveys (vessel_id, status, surveyed_on);
CREATE INDEX survey_findings_survey
    ON survey_findings (survey_id, severity);
        """,
    ),
    (
        40,
        """
CREATE TABLE parking_zones (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    daily_cents INTEGER NOT NULL CHECK (daily_cents >= 0),
    status TEXT NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'closed')),
    created_at TEXT NOT NULL
);
CREATE TABLE parking_permits (
    id INTEGER PRIMARY KEY,
    zone_id INTEGER NOT NULL REFERENCES parking_zones(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    plate TEXT NOT NULL,
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'ended', 'cancelled')),
    daily_cents INTEGER NOT NULL CHECK (daily_cents >= 0),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (ends_on > starts_on)
);
CREATE INDEX parking_permits_zone_window
    ON parking_permits (zone_id, status, starts_on, ends_on);
CREATE INDEX parking_permits_plate_window
    ON parking_permits (plate, status, starts_on, ends_on);
        """,
    ),
    (
        41,
        """
CREATE TABLE claims (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    policy_number TEXT NOT NULL,
    incident_on TEXT NOT NULL,
    description TEXT NOT NULL,
    claimed_cents INTEGER NOT NULL CHECK (claimed_cents > 0),
    approved_cents INTEGER CHECK (approved_cents IS NULL OR approved_cents >= 0),
    deductible_cents INTEGER NOT NULL DEFAULT 0 CHECK (deductible_cents >= 0),
    status TEXT NOT NULL DEFAULT 'filed'
        CHECK (status IN
            ('filed', 'under_review', 'approved', 'denied', 'paid', 'closed')),
    denial_reason TEXT,
    filed_on TEXT NOT NULL,
    created_at TEXT NOT NULL,
    CHECK (approved_cents IS NULL OR approved_cents <= claimed_cents),
    CHECK (status != 'denied' OR denial_reason IS NOT NULL)
);
CREATE TABLE claim_payments (
    id INTEGER PRIMARY KEY,
    claim_id INTEGER NOT NULL REFERENCES claims(id),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    paid_on TEXT NOT NULL,
    reference TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX claims_vessel_status
    ON claims (vessel_id, status, filed_on);
CREATE INDEX claim_payments_claim
    ON claim_payments (claim_id, paid_on);
        """,
    ),
    (
        42,
        """
CREATE TABLE comms (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    channel TEXT NOT NULL CHECK (channel IN
        ('email', 'sms', 'phone', 'in_person', 'letter')),
    direction TEXT NOT NULL CHECK (direction IN ('inbound', 'outbound')),
    subject TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    occurred_at TEXT NOT NULL,
    follow_up_on TEXT,
    status TEXT NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'done')),
    created_at TEXT NOT NULL
);
CREATE TABLE comm_preferences (
    customer_id INTEGER PRIMARY KEY REFERENCES customers(id),
    preferred_channel TEXT NOT NULL DEFAULT 'email'
        CHECK (preferred_channel IN
            ('email', 'sms', 'phone', 'in_person', 'letter')),
    marketing_opt_in INTEGER NOT NULL DEFAULT 0
        CHECK (marketing_opt_in IN (0, 1)),
    updated_at TEXT NOT NULL
);
CREATE INDEX comms_customer_occurred
    ON comms (customer_id, occurred_at);
CREATE INDEX comms_status_follow_up
    ON comms (status, follow_up_on);
        """,
    ),
    (
        43,
        """
CREATE TABLE quotes (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER REFERENCES customers(id),
    berth_id INTEGER NOT NULL REFERENCES berths(id),
    vessel_length_cm INTEGER NOT NULL CHECK (vessel_length_cm > 0),
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL,
    nightly_cents INTEGER NOT NULL CHECK (nightly_cents >= 0),
    discount_bp INTEGER NOT NULL DEFAULT 0
        CHECK (discount_bp BETWEEN 0 AND 10000),
    total_cents INTEGER NOT NULL CHECK (total_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'accepted', 'expired', 'converted')),
    expires_on TEXT NOT NULL,
    reservation_id INTEGER REFERENCES reservations(id),
    created_at TEXT NOT NULL,
    CHECK (ends_on > starts_on),
    CHECK ((status = 'converted') = (reservation_id IS NOT NULL))
);
CREATE INDEX quotes_status_expiry
    ON quotes (status, expires_on);
CREATE INDEX quotes_berth_window
    ON quotes (berth_id, starts_on, ends_on);
        """,
    ),
    (
        44,
        """
CREATE TABLE inspections (
    id INTEGER PRIMARY KEY,
    area TEXT NOT NULL CHECK (area IN
        ('dock', 'fuel', 'yard', 'electrical', 'fire', 'water')),
    inspector TEXT NOT NULL,
    inspected_on TEXT NOT NULL,
    next_due_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'passed', 'failed')),
    created_at TEXT NOT NULL,
    CHECK (next_due_on > inspected_on)
);
CREATE TABLE inspection_items (
    id INTEGER PRIMARY KEY,
    inspection_id INTEGER NOT NULL REFERENCES inspections(id),
    item TEXT NOT NULL,
    result TEXT NOT NULL CHECK (result IN ('pass', 'fail', 'na')),
    corrective_action TEXT NOT NULL DEFAULT '',
    due_on TEXT,
    resolved INTEGER NOT NULL DEFAULT 0 CHECK (resolved IN (0, 1)),
    created_at TEXT NOT NULL,
    CHECK ((result = 'fail') = (due_on IS NOT NULL))
);
CREATE INDEX inspections_area_status
    ON inspections (area, status, inspected_on);
CREATE INDEX inspection_items_inspection
    ON inspection_items (inspection_id, result, resolved);
CREATE INDEX inspection_items_due
    ON inspection_items (result, resolved, due_on);
        """,
    ),
    (
        45,
        """
CREATE TABLE gift_cards (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    initial_cents INTEGER NOT NULL CHECK (initial_cents > 0),
    balance_cents INTEGER NOT NULL CHECK (balance_cents >= 0),
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'redeemed', 'expired', 'cancelled')),
    expires_on TEXT NOT NULL,
    purchased_by_customer_id INTEGER REFERENCES customers(id),
    created_at TEXT NOT NULL,
    CHECK (balance_cents <= initial_cents)
);
CREATE TABLE gift_card_redemptions (
    id INTEGER PRIMARY KEY,
    card_id INTEGER NOT NULL REFERENCES gift_cards(id),
    invoice_id INTEGER NOT NULL REFERENCES invoices(id),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    created_at TEXT NOT NULL
);
CREATE INDEX gift_cards_status_expiry
    ON gift_cards (status, expires_on);
CREATE INDEX gift_card_redemptions_card
    ON gift_card_redemptions (card_id, id);
        """,
    ),
    (
        46,
        """
CREATE TABLE loyalty_accounts (
    customer_id INTEGER PRIMARY KEY REFERENCES customers(id),
    points INTEGER NOT NULL DEFAULT 0 CHECK (points >= 0),
    lifetime_points INTEGER NOT NULL DEFAULT 0 CHECK (lifetime_points >= 0),
    tier TEXT NOT NULL DEFAULT 'bronze'
        CHECK (tier IN ('bronze', 'silver', 'gold')),
    updated_at TEXT NOT NULL
);
CREATE TABLE loyalty_events (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    kind TEXT NOT NULL CHECK (kind IN ('earn', 'redeem', 'expire', 'adjust')),
    points INTEGER NOT NULL CHECK (points != 0),
    reference TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX loyalty_events_customer
    ON loyalty_events (customer_id, id);
CREATE UNIQUE INDEX loyalty_events_earn_reference
    ON loyalty_events (reference) WHERE kind = 'earn' AND reference != '';
        """,
    ),
    (
        47,
        """
CREATE TABLE weather_readings (
    id INTEGER PRIMARY KEY,
    observed_at TEXT NOT NULL UNIQUE,
    wind_knots INTEGER NOT NULL CHECK (wind_knots >= 0),
    gust_knots INTEGER NOT NULL CHECK (gust_knots >= wind_knots),
    direction_deg INTEGER NOT NULL CHECK (direction_deg BETWEEN 0 AND 359),
    pressure_hpa_x10 INTEGER NOT NULL
        CHECK (pressure_hpa_x10 BETWEEN 8000 AND 11000),
    temperature_c_x10 INTEGER NOT NULL
        CHECK (temperature_c_x10 BETWEEN -600 AND 600),
    visibility_m INTEGER NOT NULL CHECK (visibility_m >= 0),
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX weather_readings_observed
    ON weather_readings (observed_at);
        """,
    ),
    (
        48,
        """
CREATE TABLE equipment (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    daily_cents INTEGER NOT NULL CHECK (daily_cents >= 0),
    deposit_cents INTEGER NOT NULL DEFAULT 0 CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'retired')),
    created_at TEXT NOT NULL
);
CREATE TABLE equipment_rentals (
    id INTEGER PRIMARY KEY,
    equipment_id INTEGER NOT NULL REFERENCES equipment(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'out', 'returned', 'cancelled')),
    daily_cents INTEGER NOT NULL CHECK (daily_cents >= 0),
    deposit_cents INTEGER NOT NULL DEFAULT 0 CHECK (deposit_cents >= 0),
    deposit_returned_cents INTEGER
        CHECK (deposit_returned_cents IS NULL OR deposit_returned_cents >= 0),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (ends_on > starts_on),
    CHECK (deposit_returned_cents IS NULL
        OR deposit_returned_cents <= deposit_cents)
);
CREATE INDEX equipment_rentals_equipment_window
    ON equipment_rentals (equipment_id, status, starts_on, ends_on);
CREATE INDEX equipment_rentals_customer_status
    ON equipment_rentals (customer_id, status, starts_on);
        """,
    ),
    (
        49,
        """
CREATE TABLE cleaning_plans (
    id INTEGER PRIMARY KEY,
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    frequency_days INTEGER NOT NULL CHECK (frequency_days > 0),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'paused', 'cancelled')),
    starts_on TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE cleaning_jobs (
    id INTEGER PRIMARY KEY,
    plan_id INTEGER REFERENCES cleaning_plans(id),
    vessel_id INTEGER NOT NULL REFERENCES vessels(id),
    scheduled_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'done', 'skipped', 'cancelled')),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX cleaning_jobs_plan_date
    ON cleaning_jobs (plan_id, scheduled_on) WHERE plan_id IS NOT NULL;
CREATE INDEX cleaning_jobs_vessel_date
    ON cleaning_jobs (vessel_id, status, scheduled_on);
CREATE INDEX cleaning_plans_vessel_status
    ON cleaning_plans (vessel_id, status);
        """,
    ),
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
    (
        80,
        """
CREATE TABLE fishing_permits (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    permit_type TEXT NOT NULL
        CHECK (permit_type IN ('day', 'week', 'season')),
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL,
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'revoked', 'expired')),
    created_at TEXT NOT NULL,
    CHECK (ends_on > starts_on)
);
CREATE TABLE catch_logs (
    id INTEGER PRIMARY KEY,
    permit_id INTEGER NOT NULL REFERENCES fishing_permits(id),
    caught_on TEXT NOT NULL,
    species TEXT NOT NULL,
    weight_grams INTEGER NOT NULL CHECK (weight_grams > 0),
    released INTEGER NOT NULL DEFAULT 0 CHECK (released IN (0, 1)),
    created_at TEXT NOT NULL
);
CREATE INDEX fishing_permits_customer_status
    ON fishing_permits (customer_id, status, starts_on);
CREATE INDEX fishing_permits_status_ends
    ON fishing_permits (status, ends_on);
CREATE INDEX catch_logs_permit_date
    ON catch_logs (permit_id, caught_on);
CREATE INDEX catch_logs_species
    ON catch_logs (species, caught_on);
        """,
    ),
    (
        81,
        """
CREATE TABLE paddleboards (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'hired', 'maintenance', 'retired')),
    created_at TEXT NOT NULL
);
CREATE TABLE paddleboard_hires (
    id INTEGER PRIMARY KEY,
    board_id INTEGER NOT NULL REFERENCES paddleboards(id),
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
CREATE UNIQUE INDEX paddleboard_hires_one_out_per_board
    ON paddleboard_hires (board_id) WHERE status = 'out';
CREATE INDEX paddleboard_hires_status_hired
    ON paddleboard_hires (status, hired_at);
CREATE INDEX paddleboard_hires_customer_status
    ON paddleboard_hires (customer_id, status, hired_at);
        """,
    ),
    (
        82,
        """
CREATE TABLE dinghies (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    seats INTEGER NOT NULL CHECK (seats > 0),
    daily_cents INTEGER NOT NULL CHECK (daily_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'hired', 'maintenance', 'retired')),
    created_at TEXT NOT NULL
);
CREATE TABLE dinghy_hires (
    id INTEGER PRIMARY KEY,
    dinghy_id INTEGER NOT NULL REFERENCES dinghies(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'out', 'returned', 'cancelled')),
    charge_cents INTEGER NOT NULL CHECK (charge_cents >= 0),
    created_at TEXT NOT NULL,
    CHECK (ends_on > starts_on)
);
CREATE INDEX dinghies_status
    ON dinghies (status);
CREATE INDEX dinghy_hires_dinghy_window
    ON dinghy_hires (dinghy_id, status, starts_on, ends_on);
CREATE INDEX dinghy_hires_customer_status
    ON dinghy_hires (customer_id, status, starts_on);
        """,
    ),
    (
        83,
        """
CREATE TABLE tours (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    duration_minutes INTEGER NOT NULL CHECK (duration_minutes > 0),
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    created_at TEXT NOT NULL
);
CREATE TABLE tour_departures (
    id INTEGER PRIMARY KEY,
    tour_id INTEGER NOT NULL REFERENCES tours(id),
    departs_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'departed', 'cancelled', 'completed')),
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX tour_departures_live_slot
    ON tour_departures (tour_id, departs_at) WHERE status != 'cancelled';
CREATE TABLE tour_tickets (
    id INTEGER PRIMARY KEY,
    departure_id INTEGER NOT NULL REFERENCES tour_departures(id),
    customer_id INTEGER REFERENCES customers(id),
    passenger_name TEXT NOT NULL,
    seats INTEGER NOT NULL CHECK (seats > 0),
    fare_cents INTEGER NOT NULL CHECK (fare_cents >= 0),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'boarded', 'cancelled')),
    created_at TEXT NOT NULL
);
CREATE INDEX tour_departures_tour_time
    ON tour_departures (tour_id, status, departs_at);
CREATE INDEX tour_tickets_departure_status
    ON tour_tickets (departure_id, status);
CREATE INDEX tour_tickets_customer
    ON tour_tickets (customer_id, status);
        """,
    ),
    (
        84,
        """
CREATE TABLE boat_shows (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    starts_on TEXT NOT NULL,
    ends_on TEXT NOT NULL,
    created_at TEXT NOT NULL,
    CHECK (ends_on >= starts_on)
);
CREATE TABLE exhibitor_stands (
    id INTEGER PRIMARY KEY,
    show_id INTEGER NOT NULL REFERENCES boat_shows(id),
    exhibitor TEXT NOT NULL,
    stand_code TEXT NOT NULL,
    area_m2 INTEGER NOT NULL CHECK (area_m2 > 0),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    status TEXT NOT NULL DEFAULT 'reserved'
        CHECK (status IN ('reserved', 'confirmed', 'cancelled')),
    invoice_id INTEGER REFERENCES invoices(id),
    customer_id INTEGER REFERENCES customers(id),
    created_at TEXT NOT NULL,
    UNIQUE (show_id, stand_code),
    CHECK (invoice_id IS NULL OR status = 'confirmed')
);
CREATE INDEX exhibitor_stands_show_status
    ON exhibitor_stands (show_id, status);
CREATE INDEX exhibitor_stands_customer_status
    ON exhibitor_stands (customer_id, status);
CREATE INDEX boat_shows_starts_on
    ON boat_shows (starts_on);
        """,
    ),
    (
        85,
        """
CREATE TABLE jetskis (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    fuel_percent INTEGER NOT NULL DEFAULT 100
        CHECK (fuel_percent BETWEEN 0 AND 100),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'hired', 'maintenance', 'retired')),
    created_at TEXT NOT NULL
);
CREATE TABLE jetski_hires (
    id INTEGER PRIMARY KEY,
    jetski_id INTEGER NOT NULL REFERENCES jetskis(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    hired_at TEXT NOT NULL,
    returned_at TEXT,
    fuel_out_percent INTEGER NOT NULL
        CHECK (fuel_out_percent BETWEEN 0 AND 100),
    fuel_in_percent INTEGER
        CHECK (fuel_in_percent IS NULL OR fuel_in_percent BETWEEN 0 AND 100),
    status TEXT NOT NULL DEFAULT 'out'
        CHECK (status IN ('out', 'returned', 'lost')),
    charge_cents INTEGER CHECK (charge_cents IS NULL OR charge_cents >= 0),
    created_at TEXT NOT NULL,
    CHECK ((status = 'returned') = (returned_at IS NOT NULL)),
    CHECK ((status = 'returned') = (fuel_in_percent IS NOT NULL)),
    CHECK ((status = 'returned') = (charge_cents IS NOT NULL)),
    CHECK (returned_at IS NULL OR returned_at >= hired_at)
);
CREATE UNIQUE INDEX jetski_hires_one_out_per_jetski
    ON jetski_hires (jetski_id) WHERE status = 'out';
CREATE INDEX jetski_hires_status_hired
    ON jetski_hires (status, hired_at);
CREATE INDEX jetski_hires_customer_status
    ON jetski_hires (customer_id, status, hired_at);
CREATE INDEX jetskis_status_fuel
    ON jetskis (status, fuel_percent);
        """,
    ),
    (
        86,
        """
CREATE TABLE parasail_slots (
    id INTEGER PRIMARY KEY,
    departs_at TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'departed', 'cancelled', 'completed')),
    wind_knots INTEGER CHECK (wind_knots IS NULL OR wind_knots >= 0),
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX parasail_slots_live_departure
    ON parasail_slots (departs_at) WHERE status != 'cancelled';
CREATE INDEX parasail_slots_status_departure
    ON parasail_slots (status, departs_at);
CREATE TABLE parasail_bookings (
    id INTEGER PRIMARY KEY,
    slot_id INTEGER NOT NULL REFERENCES parasail_slots(id),
    customer_id INTEGER REFERENCES customers(id),
    passenger_name TEXT NOT NULL,
    seats INTEGER NOT NULL CHECK (seats > 0),
    fare_cents INTEGER NOT NULL CHECK (fare_cents >= 0),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'boarded', 'cancelled')),
    created_at TEXT NOT NULL
);
CREATE INDEX parasail_bookings_slot_status
    ON parasail_bookings (slot_id, status);
CREATE INDEX parasail_bookings_customer
    ON parasail_bookings (customer_id, status);
        """,
    ),
)
