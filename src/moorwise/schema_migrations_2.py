"""Append-only migrations 18-33.

Never edit a shipped migration; add the next one to the last chunk
module (or a new chunk) and keep versions contiguous from 1.
"""

from __future__ import annotations

MIGRATIONS_2: tuple[tuple[int, str], ...] = (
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
)
