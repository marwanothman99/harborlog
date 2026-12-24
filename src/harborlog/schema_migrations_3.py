"""Append-only migrations 34-49.

Never edit a shipped migration; add the next one to the last chunk
module (or a new chunk) and keep versions contiguous from 1.
"""

from __future__ import annotations

MIGRATIONS_3: tuple[tuple[int, str], ...] = (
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
)
