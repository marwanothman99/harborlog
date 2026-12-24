"""Append-only migrations 162 onwards.

Never edit a shipped migration; add the next one to the last chunk
module (or a new chunk) and keep versions contiguous from 1.
"""

from __future__ import annotations

MIGRATIONS_23: tuple[tuple[int, str], ...] = (
    (
        162,
        """
CREATE TABLE curling_sheets (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL DEFAULT 'indoor'
        CHECK (kind IN ('indoor', 'outdoor')),
    sheet_size TEXT NOT NULL DEFAULT 'championship'
        CHECK (sheet_size IN ('championship', 'standard', 'training')),
    surface TEXT NOT NULL DEFAULT 'artificial-ice'
        CHECK (surface IN ('artificial-ice', 'natural-ice',
            'synthetic-ice')),
    length_cm INTEGER NOT NULL CHECK (length_cm BETWEEN 2400 AND 4600),
    width_cm INTEGER NOT NULL CHECK (width_cm BETWEEN 300 AND 520),
    ceiling_cm INTEGER NOT NULL DEFAULT 0
        CHECK (ceiling_cm = 0 OR ceiling_cm BETWEEN 500 AND 1500),
    houses INTEGER NOT NULL DEFAULT 2 CHECK (houses IN (1, 2)),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 2000),
    changing_rooms INTEGER NOT NULL DEFAULT 0
        CHECK (changing_rooms BETWEEN 0 AND 8),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    scoreboard INTEGER NOT NULL DEFAULT 0 CHECK (scoreboard IN (0, 1)),
    pebbler INTEGER NOT NULL DEFAULT 0 CHECK (pebbler IN (0, 1)),
    hacks INTEGER NOT NULL DEFAULT 0 CHECK (hacks IN (0, 1)),
    stones_available INTEGER NOT NULL DEFAULT 0
        CHECK (stones_available BETWEEN 0 AND 32),
    broom_sets INTEGER NOT NULL DEFAULT 0
        CHECK (broom_sets >= 0 AND broom_sets <= capacity),
    shoe_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (shoe_pairs >= 0 AND shoe_pairs <= capacity),
    slider_sets INTEGER NOT NULL DEFAULT 0
        CHECK (slider_sets >= 0 AND slider_sets <= capacity),
    gripper_sets INTEGER NOT NULL DEFAULT 0
        CHECK (gripper_sets >= 0 AND gripper_sets <= capacity),
    stabilizer_sets INTEGER NOT NULL DEFAULT 0
        CHECK (stabilizer_sets >= 0 AND stabilizer_sets <= capacity),
    helmet_sets INTEGER NOT NULL DEFAULT 0
        CHECK (helmet_sets >= 0 AND helmet_sets <= capacity),
    stone_cents INTEGER NOT NULL DEFAULT 0 CHECK (stone_cents >= 0),
    broom_cents INTEGER NOT NULL DEFAULT 0 CHECK (broom_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    slider_cents INTEGER NOT NULL DEFAULT 0 CHECK (slider_cents >= 0),
    gripper_cents INTEGER NOT NULL DEFAULT 0 CHECK (gripper_cents >= 0),
    stabilizer_cents INTEGER NOT NULL DEFAULT 0
        CHECK (stabilizer_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK (surface != 'natural-ice' OR kind = 'outdoor'),
    CHECK (surface != 'synthetic-ice' OR sheet_size != 'championship'),
    CHECK ((sheet_size = 'championship' AND capacity BETWEEN 16 AND 24
            AND length_cm BETWEEN 4400 AND 4600
            AND width_cm BETWEEN 440 AND 520 AND houses = 2 AND hacks = 1)
        OR (sheet_size = 'standard' AND capacity BETWEEN 12 AND 20
            AND length_cm BETWEEN 3600 AND 4300
            AND width_cm BETWEEN 380 AND 430 AND houses = 2 AND hacks = 1)
        OR (sheet_size = 'training' AND capacity BETWEEN 8 AND 16
            AND length_cm BETWEEN 2400 AND 3500
            AND width_cm BETWEEN 300 AND 370)),
    CHECK ((kind = 'indoor' AND ceiling_cm BETWEEN 500 AND 1500
            AND floodlit = 0)
        OR (kind = 'outdoor' AND ceiling_cm = 0))
);
CREATE INDEX curling_sheets_kind_status
    ON curling_sheets (kind, status, code);
CREATE TABLE curling_bookings (
    id INTEGER PRIMARY KEY,
    sheet_id INTEGER NOT NULL REFERENCES curling_sheets(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 24),
    format TEXT NOT NULL DEFAULT 'four-a-side'
        CHECK (format IN ('four-a-side', 'mixed-doubles',
            'delivery-practice')),
    purpose TEXT NOT NULL DEFAULT 'match'
        CHECK (purpose IN ('match', 'practice', 'coaching',
            'tournament')),
    division TEXT NOT NULL DEFAULT 'mixed'
        CHECK (division IN ('men', 'women', 'mixed', 'junior',
            'masters')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'all-levels', 'advanced')),
    coach TEXT NOT NULL DEFAULT '',
    referee TEXT NOT NULL DEFAULT '',
    umpire TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    ends INTEGER NOT NULL DEFAULT 8 CHECK (ends BETWEEN 1 AND 10),
    end_minutes INTEGER NOT NULL DEFAULT 15
        CHECK (end_minutes IN (12, 15, 18)),
    extra_ends INTEGER NOT NULL DEFAULT 0
        CHECK (extra_ends IN (0, 1)),
    draw_shot INTEGER NOT NULL DEFAULT 0 CHECK (draw_shot IN (0, 1)),
    ice_prepared INTEGER NOT NULL DEFAULT 0
        CHECK (ice_prepared IN (0, 1)),
    houses_used INTEGER NOT NULL DEFAULT 2
        CHECK (houses_used IN (1, 2)),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 20),
    stones_used INTEGER NOT NULL DEFAULT 16
        CHECK (stones_used BETWEEN 1 AND 32),
    brooms_used INTEGER NOT NULL DEFAULT 0
        CHECK (brooms_used >= 0 AND brooms_used <= guests),
    shoes_used INTEGER NOT NULL DEFAULT 0
        CHECK (shoes_used >= 0 AND shoes_used <= guests),
    sliders_used INTEGER NOT NULL DEFAULT 0
        CHECK (sliders_used >= 0 AND sliders_used <= guests),
    grippers_used INTEGER NOT NULL DEFAULT 0
        CHECK (grippers_used >= 0 AND grippers_used <= guests),
    stabilizers_used INTEGER NOT NULL DEFAULT 0
        CHECK (stabilizers_used >= 0 AND stabilizers_used <= guests),
    helmets_used INTEGER NOT NULL DEFAULT 0
        CHECK (helmets_used >= 0 AND helmets_used <= guests),
    stone_cents INTEGER NOT NULL DEFAULT 0 CHECK (stone_cents >= 0),
    broom_cents INTEGER NOT NULL DEFAULT 0 CHECK (broom_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    slider_cents INTEGER NOT NULL DEFAULT 0 CHECK (slider_cents >= 0),
    gripper_cents INTEGER NOT NULL DEFAULT 0 CHECK (gripper_cents >= 0),
    stabilizer_cents INTEGER NOT NULL DEFAULT 0
        CHECK (stabilizer_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format = 'four-a-side' AND guests >= 8 AND houses_used = 2)
        OR (format = 'mixed-doubles' AND guests = 4 AND houses_used = 2
            AND division IN ('mixed', 'junior', 'masters')
            AND end_minutes <= 15)
        OR (format = 'delivery-practice' AND guests >= 1
            AND houses_used = 1)),
    CHECK (format != 'delivery-practice'
        OR purpose NOT IN ('match', 'tournament')),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (purpose NOT IN ('match', 'tournament') OR referee != ''),
    CHECK (purpose != 'tournament'
        OR (umpire != '' AND level != 'beginner')),
    CHECK (umpire = '' OR umpire != referee),
    CHECK (division != 'junior'
        OR (youngest_age >= 6 AND youngest_age < 18
            AND ends <= 8 AND end_minutes <= 15)),
    CHECK (division != 'masters'
        OR youngest_age = 0 OR youngest_age >= 35),
    CHECK (youngest_age = 0 OR youngest_age >= 6),
    CHECK (youngest_age = 0 OR youngest_age >= 12 OR coach != ''),
    CHECK (youngest_age = 0 OR youngest_age >= 12
        OR (ends <= 6 AND end_minutes <= 12
            AND helmets_used >= guests)),
    CHECK (purpose NOT IN ('match', 'tournament')
        OR (ends IN (8, 10) AND ice_prepared = 1
            AND brooms_used >= guests AND shoes_used >= guests
            AND ((format = 'four-a-side' AND stones_used = 16)
                OR (format = 'mixed-doubles' AND ends = 8
                    AND stones_used = 12)))),
    CHECK (format != 'four-a-side' OR division = 'junior'
        OR purpose NOT IN ('match', 'tournament')
        OR end_minutes >= 15),
    CHECK (extra_ends = 0 OR purpose = 'tournament'),
    CHECK (draw_shot = 0
        OR (purpose = 'tournament' AND extra_ends = 1))
);
CREATE INDEX curling_bookings_sheet_window
    ON curling_bookings (sheet_id, status, starts_at, ends_at);
CREATE INDEX curling_bookings_customer
    ON curling_bookings (customer_id, status);
        """,
    ),
    (
        163,
        """
CREATE TABLE sledge_hockey_rinks (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL DEFAULT 'indoor'
        CHECK (kind IN ('indoor', 'outdoor')),
    rink_size TEXT NOT NULL DEFAULT 'championship'
        CHECK (rink_size IN ('championship', 'standard', 'training')),
    surface TEXT NOT NULL DEFAULT 'artificial-ice'
        CHECK (surface IN ('artificial-ice', 'natural-ice',
            'synthetic-ice')),
    length_cm INTEGER NOT NULL CHECK (length_cm BETWEEN 3000 AND 6100),
    width_cm INTEGER NOT NULL CHECK (width_cm BETWEEN 1500 AND 3000),
    ceiling_cm INTEGER NOT NULL DEFAULT 0
        CHECK (ceiling_cm = 0 OR ceiling_cm BETWEEN 600 AND 1500),
    goals INTEGER NOT NULL DEFAULT 2 CHECK (goals IN (1, 2)),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 3000),
    changing_rooms INTEGER NOT NULL DEFAULT 0
        CHECK (changing_rooms BETWEEN 0 AND 8),
    accessible_changing_rooms INTEGER NOT NULL DEFAULT 0
        CHECK (accessible_changing_rooms BETWEEN 0 AND 8
            AND accessible_changing_rooms <= changing_rooms),
    penalty_boxes INTEGER NOT NULL DEFAULT 0
        CHECK (penalty_boxes BETWEEN 0 AND 2),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    scoreboard INTEGER NOT NULL DEFAULT 0 CHECK (scoreboard IN (0, 1)),
    goal_nets INTEGER NOT NULL DEFAULT 0 CHECK (goal_nets IN (0, 1)),
    boards INTEGER NOT NULL DEFAULT 0 CHECK (boards IN (0, 1)),
    glass INTEGER NOT NULL DEFAULT 0 CHECK (glass IN (0, 1)),
    accessible_benches INTEGER NOT NULL DEFAULT 0
        CHECK (accessible_benches IN (0, 1)),
    resurfacer INTEGER NOT NULL DEFAULT 0 CHECK (resurfacer IN (0, 1)),
    pucks_available INTEGER NOT NULL DEFAULT 0
        CHECK (pucks_available BETWEEN 0 AND 36),
    sledge_sets INTEGER NOT NULL DEFAULT 0
        CHECK (sledge_sets >= 0 AND sledge_sets <= capacity),
    stick_pair_sets INTEGER NOT NULL DEFAULT 0
        CHECK (stick_pair_sets >= 0 AND stick_pair_sets <= capacity),
    helmet_sets INTEGER NOT NULL DEFAULT 0
        CHECK (helmet_sets >= 0 AND helmet_sets <= capacity),
    glove_sets INTEGER NOT NULL DEFAULT 0
        CHECK (glove_sets >= 0 AND glove_sets <= capacity),
    pad_sets INTEGER NOT NULL DEFAULT 0
        CHECK (pad_sets >= 0 AND pad_sets <= capacity),
    keeper_kits INTEGER NOT NULL DEFAULT 0
        CHECK (keeper_kits BETWEEN 0 AND 4),
    puck_cents INTEGER NOT NULL DEFAULT 0 CHECK (puck_cents >= 0),
    sledge_cents INTEGER NOT NULL DEFAULT 0 CHECK (sledge_cents >= 0),
    stick_pair_cents INTEGER NOT NULL DEFAULT 0
        CHECK (stick_pair_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    pad_cents INTEGER NOT NULL DEFAULT 0 CHECK (pad_cents >= 0),
    keeper_kit_cents INTEGER NOT NULL DEFAULT 0
        CHECK (keeper_kit_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK (surface != 'natural-ice' OR kind = 'outdoor'),
    CHECK (surface != 'synthetic-ice' OR rink_size != 'championship'),
    CHECK ((rink_size = 'championship' AND capacity BETWEEN 24 AND 36
            AND length_cm BETWEEN 5600 AND 6100
            AND width_cm BETWEEN 2600 AND 3000 AND goals = 2
            AND boards = 1)
        OR (rink_size = 'standard' AND capacity BETWEEN 18 AND 30
            AND length_cm BETWEEN 4500 AND 5500
            AND width_cm BETWEEN 2200 AND 2500 AND goals = 2
            AND boards = 1)
        OR (rink_size = 'training' AND capacity BETWEEN 10 AND 22
            AND length_cm BETWEEN 3000 AND 4400
            AND width_cm BETWEEN 1500 AND 2100)),
    CHECK ((kind = 'indoor' AND ceiling_cm BETWEEN 600 AND 1500
            AND floodlit = 0)
        OR (kind = 'outdoor' AND ceiling_cm = 0)),
    CHECK (glass = 0 OR boards = 1)
);
CREATE INDEX sledge_hockey_rinks_kind_status
    ON sledge_hockey_rinks (kind, status, code);
CREATE TABLE sledge_hockey_bookings (
    id INTEGER PRIMARY KEY,
    rink_id INTEGER NOT NULL REFERENCES sledge_hockey_rinks(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 36),
    format TEXT NOT NULL DEFAULT 'six-a-side'
        CHECK (format IN ('six-a-side', 'three-on-three',
            'goalie-practice')),
    purpose TEXT NOT NULL DEFAULT 'match'
        CHECK (purpose IN ('match', 'practice', 'coaching',
            'tournament')),
    division TEXT NOT NULL DEFAULT 'open'
        CHECK (division IN ('open', 'women', 'mixed', 'junior',
            'masters')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'all-levels', 'advanced')),
    coach TEXT NOT NULL DEFAULT '',
    referee TEXT NOT NULL DEFAULT '',
    linesman TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    periods INTEGER NOT NULL DEFAULT 3 CHECK (periods BETWEEN 1 AND 3),
    period_minutes INTEGER NOT NULL DEFAULT 15
        CHECK (period_minutes IN (10, 12, 15)),
    overtime_minutes INTEGER NOT NULL DEFAULT 0
        CHECK (overtime_minutes IN (0, 5, 10)),
    penalty_shootout INTEGER NOT NULL DEFAULT 0
        CHECK (penalty_shootout IN (0, 1)),
    ice_resurfaced INTEGER NOT NULL DEFAULT 0
        CHECK (ice_resurfaced IN (0, 1)),
    goals_used INTEGER NOT NULL DEFAULT 2 CHECK (goals_used IN (1, 2)),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 25),
    pucks_used INTEGER NOT NULL DEFAULT 1
        CHECK (pucks_used BETWEEN 1 AND 24),
    sledges_used INTEGER NOT NULL DEFAULT 0
        CHECK (sledges_used >= 0 AND sledges_used <= guests),
    stick_pairs_used INTEGER NOT NULL DEFAULT 0
        CHECK (stick_pairs_used >= 0 AND stick_pairs_used <= guests),
    helmets_used INTEGER NOT NULL DEFAULT 0
        CHECK (helmets_used >= 0 AND helmets_used <= guests),
    gloves_used INTEGER NOT NULL DEFAULT 0
        CHECK (gloves_used >= 0 AND gloves_used <= guests),
    pads_used INTEGER NOT NULL DEFAULT 0
        CHECK (pads_used >= 0 AND pads_used <= guests),
    keeper_kits_used INTEGER NOT NULL DEFAULT 0
        CHECK (keeper_kits_used BETWEEN 0 AND 4),
    puck_cents INTEGER NOT NULL DEFAULT 0 CHECK (puck_cents >= 0),
    sledge_cents INTEGER NOT NULL DEFAULT 0 CHECK (sledge_cents >= 0),
    stick_pair_cents INTEGER NOT NULL DEFAULT 0
        CHECK (stick_pair_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    pad_cents INTEGER NOT NULL DEFAULT 0 CHECK (pad_cents >= 0),
    keeper_kit_cents INTEGER NOT NULL DEFAULT 0
        CHECK (keeper_kit_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format = 'six-a-side' AND guests >= 12 AND goals_used = 2)
        OR (format = 'three-on-three' AND guests BETWEEN 6 AND 18
            AND goals_used = 2 AND period_minutes <= 12)
        OR (format = 'goalie-practice' AND guests >= 1
            AND goals_used = 1 AND keeper_kits_used <= 2)),
    CHECK (format != 'goalie-practice'
        OR purpose NOT IN ('match', 'tournament')),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (purpose NOT IN ('match', 'tournament') OR referee != ''),
    CHECK (purpose != 'tournament'
        OR (linesman != '' AND level != 'beginner')),
    CHECK (linesman = '' OR linesman != referee),
    CHECK (division != 'junior'
        OR (youngest_age >= 6 AND youngest_age < 18
            AND period_minutes <= 12)),
    CHECK (division != 'masters'
        OR youngest_age = 0 OR youngest_age >= 35),
    CHECK (youngest_age = 0 OR youngest_age >= 6),
    CHECK (youngest_age = 0 OR youngest_age >= 12 OR coach != ''),
    CHECK (youngest_age = 0 OR youngest_age >= 12
        OR period_minutes <= 10),
    CHECK (youngest_age = 0 OR youngest_age >= 18
        OR helmets_used >= guests),
    CHECK (purpose NOT IN ('match', 'tournament')
        OR (periods = 3 AND pucks_used >= 3
            AND keeper_kits_used >= 2 AND sledges_used >= guests
            AND stick_pairs_used >= guests AND helmets_used >= guests
            AND ice_resurfaced = 1)),
    CHECK (format != 'six-a-side' OR division = 'junior'
        OR purpose NOT IN ('match', 'tournament')
        OR period_minutes = 15),
    CHECK (overtime_minutes = 0 OR purpose = 'tournament'),
    CHECK (penalty_shootout = 0
        OR (purpose = 'tournament' AND overtime_minutes > 0))
);
CREATE INDEX sledge_hockey_bookings_rink_window
    ON sledge_hockey_bookings (rink_id, status, starts_at, ends_at);
CREATE INDEX sledge_hockey_bookings_customer
    ON sledge_hockey_bookings (customer_id, status);
        """,
    ),
)
