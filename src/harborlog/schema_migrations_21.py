"""Append-only migrations 159-160.

Never edit a shipped migration; add the next one to the last chunk
module (or a new chunk) and keep versions contiguous from 1.
"""

from __future__ import annotations

MIGRATIONS_21: tuple[tuple[int, str], ...] = (
    (
        159,
        """
CREATE TABLE broomball_rinks (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL DEFAULT 'indoor'
        CHECK (kind IN ('indoor', 'outdoor')),
    rink_size TEXT NOT NULL DEFAULT 'full'
        CHECK (rink_size IN ('full', 'small', 'training')),
    surface TEXT NOT NULL DEFAULT 'artificial-ice'
        CHECK (surface IN ('artificial-ice', 'natural-ice',
            'synthetic-ice')),
    length_cm INTEGER NOT NULL CHECK (length_cm BETWEEN 2500 AND 6100),
    width_cm INTEGER NOT NULL CHECK (width_cm BETWEEN 1200 AND 3000),
    ceiling_cm INTEGER NOT NULL DEFAULT 0
        CHECK (ceiling_cm = 0 OR ceiling_cm BETWEEN 600 AND 1500),
    goals INTEGER NOT NULL DEFAULT 2 CHECK (goals IN (1, 2)),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 2000),
    changing_rooms INTEGER NOT NULL DEFAULT 0
        CHECK (changing_rooms BETWEEN 0 AND 8),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    scoreboard INTEGER NOT NULL DEFAULT 0 CHECK (scoreboard IN (0, 1)),
    goal_nets INTEGER NOT NULL DEFAULT 0 CHECK (goal_nets IN (0, 1)),
    boards INTEGER NOT NULL DEFAULT 0 CHECK (boards IN (0, 1)),
    penalty_box INTEGER NOT NULL DEFAULT 0 CHECK (penalty_box IN (0, 1)),
    resurfacer INTEGER NOT NULL DEFAULT 0 CHECK (resurfacer IN (0, 1)),
    balls_available INTEGER NOT NULL DEFAULT 0
        CHECK (balls_available BETWEEN 0 AND 24),
    broom_sets INTEGER NOT NULL DEFAULT 0
        CHECK (broom_sets >= 0 AND broom_sets <= capacity),
    shoe_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (shoe_pairs >= 0 AND shoe_pairs <= capacity),
    helmet_sets INTEGER NOT NULL DEFAULT 0
        CHECK (helmet_sets >= 0 AND helmet_sets <= capacity),
    bib_sets INTEGER NOT NULL DEFAULT 0
        CHECK (bib_sets >= 0 AND bib_sets <= capacity),
    keeper_kits INTEGER NOT NULL DEFAULT 0
        CHECK (keeper_kits BETWEEN 0 AND 4),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    broom_cents INTEGER NOT NULL DEFAULT 0 CHECK (broom_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
    keeper_kit_cents INTEGER NOT NULL DEFAULT 0
        CHECK (keeper_kit_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK (surface != 'natural-ice' OR kind = 'outdoor'),
    CHECK (surface != 'synthetic-ice' OR rink_size != 'full'),
    CHECK ((rink_size = 'full' AND capacity BETWEEN 24 AND 36
            AND length_cm BETWEEN 5600 AND 6100
            AND width_cm BETWEEN 2600 AND 3000 AND goals = 2
            AND boards = 1)
        OR (rink_size = 'small' AND capacity BETWEEN 16 AND 28
            AND length_cm BETWEEN 4000 AND 5000
            AND width_cm BETWEEN 2000 AND 2500 AND goals = 2
            AND boards = 1)
        OR (rink_size = 'training' AND capacity BETWEEN 10 AND 18
            AND length_cm BETWEEN 2500 AND 3500
            AND width_cm BETWEEN 1200 AND 1800)),
    CHECK ((kind = 'indoor' AND ceiling_cm BETWEEN 600 AND 1500
            AND floodlit = 0)
        OR (kind = 'outdoor' AND ceiling_cm = 0)),
    CHECK (penalty_box = 0 OR scoreboard = 1)
);
CREATE INDEX broomball_rinks_kind_status
    ON broomball_rinks (kind, status, code);
CREATE TABLE broomball_bookings (
    id INTEGER PRIMARY KEY,
    rink_id INTEGER NOT NULL REFERENCES broomball_rinks(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 36),
    format TEXT NOT NULL DEFAULT 'six-a-side'
        CHECK (format IN ('six-a-side', 'four-a-side',
            'goalkeeper-practice')),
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
    second_referee TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    halves INTEGER NOT NULL DEFAULT 2 CHECK (halves IN (1, 2)),
    half_minutes INTEGER NOT NULL DEFAULT 18
        CHECK (half_minutes IN (12, 15, 18, 20)),
    extra_time_minutes INTEGER NOT NULL DEFAULT 0
        CHECK (extra_time_minutes IN (0, 5, 10)),
    penalty_shootout INTEGER NOT NULL DEFAULT 0
        CHECK (penalty_shootout IN (0, 1)),
    ice_resurfaced INTEGER NOT NULL DEFAULT 0
        CHECK (ice_resurfaced IN (0, 1)),
    goals_used INTEGER NOT NULL DEFAULT 2 CHECK (goals_used IN (1, 2)),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 25),
    balls_used INTEGER NOT NULL DEFAULT 1
        CHECK (balls_used BETWEEN 1 AND 12),
    brooms_used INTEGER NOT NULL DEFAULT 0
        CHECK (brooms_used >= 0 AND brooms_used <= guests),
    shoes_used INTEGER NOT NULL DEFAULT 0
        CHECK (shoes_used >= 0 AND shoes_used <= guests),
    helmets_used INTEGER NOT NULL DEFAULT 0
        CHECK (helmets_used >= 0 AND helmets_used <= guests),
    bibs_used INTEGER NOT NULL DEFAULT 0
        CHECK (bibs_used >= 0 AND bibs_used <= guests),
    keeper_kits_used INTEGER NOT NULL DEFAULT 0
        CHECK (keeper_kits_used BETWEEN 0 AND 4),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    broom_cents INTEGER NOT NULL DEFAULT 0 CHECK (broom_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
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
    CHECK ((format = 'six-a-side' AND guests >= 12
            AND goals_used = 2)
        OR (format = 'four-a-side' AND guests >= 8
            AND goals_used = 2 AND half_minutes <= 15)
        OR (format = 'goalkeeper-practice' AND guests >= 1
            AND goals_used = 1 AND half_minutes <= 12
            AND keeper_kits_used <= 2)),
    CHECK (format != 'goalkeeper-practice'
        OR purpose NOT IN ('match', 'tournament')),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (purpose NOT IN ('match', 'tournament') OR referee != ''),
    CHECK (purpose != 'tournament'
        OR (second_referee != '' AND level != 'beginner')),
    CHECK (second_referee = '' OR second_referee != referee),
    CHECK (division != 'junior'
        OR (youngest_age >= 6 AND youngest_age < 18
            AND half_minutes <= 15)),
    CHECK (division != 'masters'
        OR youngest_age = 0 OR youngest_age >= 35),
    CHECK (division != 'women' OR half_minutes <= 15),
    CHECK (youngest_age = 0 OR youngest_age >= 6),
    CHECK (youngest_age = 0 OR youngest_age >= 12 OR coach != ''),
    CHECK (youngest_age = 0 OR youngest_age >= 12
        OR half_minutes <= 12),
    CHECK (youngest_age = 0 OR youngest_age >= 18
        OR helmets_used >= guests),
    CHECK (purpose NOT IN ('match', 'tournament')
        OR (halves = 2 AND balls_used >= 2
            AND keeper_kits_used >= 2 AND brooms_used >= guests
            AND shoes_used >= guests AND helmets_used >= guests
            AND ice_resurfaced = 1)),
    CHECK (format != 'six-a-side'
        OR division NOT IN ('men', 'mixed', 'masters')
        OR purpose NOT IN ('match', 'tournament')
        OR half_minutes = 18),
    CHECK (extra_time_minutes = 0 OR purpose = 'tournament'),
    CHECK (penalty_shootout = 0
        OR (purpose = 'tournament' AND extra_time_minutes > 0))
);
CREATE INDEX broomball_bookings_rink_window
    ON broomball_bookings (rink_id, status, starts_at, ends_at);
CREATE INDEX broomball_bookings_customer
    ON broomball_bookings (customer_id, status);
        """,
    ),
    (
        160,
        """
CREATE TABLE roller_hockey_rinks (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL DEFAULT 'indoor'
        CHECK (kind IN ('indoor', 'outdoor')),
    rink_size TEXT NOT NULL DEFAULT 'championship'
        CHECK (rink_size IN ('championship', 'standard', 'training')),
    surface TEXT NOT NULL DEFAULT 'sport-court'
        CHECK (surface IN ('sport-court', 'polished-concrete',
            'asphalt', 'acrylic')),
    length_cm INTEGER NOT NULL CHECK (length_cm BETWEEN 2500 AND 6000),
    width_cm INTEGER NOT NULL CHECK (width_cm BETWEEN 1200 AND 3000),
    ceiling_cm INTEGER NOT NULL DEFAULT 0
        CHECK (ceiling_cm = 0 OR ceiling_cm BETWEEN 600 AND 1500),
    goals INTEGER NOT NULL DEFAULT 2 CHECK (goals IN (1, 2)),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 2000),
    changing_rooms INTEGER NOT NULL DEFAULT 0
        CHECK (changing_rooms BETWEEN 0 AND 8),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    scoreboard INTEGER NOT NULL DEFAULT 0 CHECK (scoreboard IN (0, 1)),
    goal_nets INTEGER NOT NULL DEFAULT 0 CHECK (goal_nets IN (0, 1)),
    boards INTEGER NOT NULL DEFAULT 0 CHECK (boards IN (0, 1)),
    penalty_box INTEGER NOT NULL DEFAULT 0 CHECK (penalty_box IN (0, 1)),
    pucks_available INTEGER NOT NULL DEFAULT 0
        CHECK (pucks_available BETWEEN 0 AND 36),
    stick_sets INTEGER NOT NULL DEFAULT 0
        CHECK (stick_sets >= 0 AND stick_sets <= capacity),
    skate_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (skate_pairs >= 0 AND skate_pairs <= capacity),
    helmet_sets INTEGER NOT NULL DEFAULT 0
        CHECK (helmet_sets >= 0 AND helmet_sets <= capacity),
    glove_sets INTEGER NOT NULL DEFAULT 0
        CHECK (glove_sets >= 0 AND glove_sets <= capacity),
    shin_guard_sets INTEGER NOT NULL DEFAULT 0
        CHECK (shin_guard_sets >= 0 AND shin_guard_sets <= capacity),
    keeper_kits INTEGER NOT NULL DEFAULT 0
        CHECK (keeper_kits BETWEEN 0 AND 4),
    puck_cents INTEGER NOT NULL DEFAULT 0 CHECK (puck_cents >= 0),
    stick_cents INTEGER NOT NULL DEFAULT 0 CHECK (stick_cents >= 0),
    skate_cents INTEGER NOT NULL DEFAULT 0 CHECK (skate_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    shin_guard_cents INTEGER NOT NULL DEFAULT 0
        CHECK (shin_guard_cents >= 0),
    keeper_kit_cents INTEGER NOT NULL DEFAULT 0
        CHECK (keeper_kit_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK (surface NOT IN ('asphalt', 'acrylic')
        OR kind = 'outdoor'),
    CHECK (rink_size != 'championship'
        OR surface IN ('sport-court', 'polished-concrete')),
    CHECK ((rink_size = 'championship' AND capacity BETWEEN 20 AND 30
            AND length_cm BETWEEN 5000 AND 6000
            AND width_cm BETWEEN 2500 AND 3000 AND goals = 2
            AND boards = 1)
        OR (rink_size = 'standard' AND capacity BETWEEN 16 AND 24
            AND length_cm BETWEEN 4000 AND 4900
            AND width_cm BETWEEN 2000 AND 2400 AND goals = 2
            AND boards = 1)
        OR (rink_size = 'training' AND capacity BETWEEN 10 AND 20
            AND length_cm BETWEEN 2500 AND 3900
            AND width_cm BETWEEN 1200 AND 1900)),
    CHECK ((kind = 'indoor' AND ceiling_cm BETWEEN 600 AND 1500
            AND floodlit = 0)
        OR (kind = 'outdoor' AND ceiling_cm = 0)),
    CHECK (penalty_box = 0 OR scoreboard = 1)
);
CREATE INDEX roller_hockey_rinks_kind_status
    ON roller_hockey_rinks (kind, status, code);
CREATE TABLE roller_hockey_bookings (
    id INTEGER PRIMARY KEY,
    rink_id INTEGER NOT NULL REFERENCES roller_hockey_rinks(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 30),
    format TEXT NOT NULL DEFAULT 'four-a-side'
        CHECK (format IN ('four-a-side', 'three-a-side',
            'two-a-side', 'goalie-practice')),
    purpose TEXT NOT NULL DEFAULT 'match'
        CHECK (purpose IN ('match', 'practice', 'coaching',
            'tournament')),
    division TEXT NOT NULL DEFAULT 'men'
        CHECK (division IN ('men', 'women', 'mixed', 'junior',
            'masters')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'all-levels', 'advanced')),
    coach TEXT NOT NULL DEFAULT '',
    referee TEXT NOT NULL DEFAULT '',
    linesman TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    periods INTEGER NOT NULL DEFAULT 3 CHECK (periods IN (1, 2, 3)),
    period_minutes INTEGER NOT NULL DEFAULT 20
        CHECK (period_minutes IN (12, 15, 20)),
    body_checking INTEGER NOT NULL DEFAULT 0
        CHECK (body_checking IN (0, 1)),
    extra_time_minutes INTEGER NOT NULL DEFAULT 0
        CHECK (extra_time_minutes IN (0, 5)),
    penalty_shootout INTEGER NOT NULL DEFAULT 0
        CHECK (penalty_shootout IN (0, 1)),
    goals_used INTEGER NOT NULL DEFAULT 2 CHECK (goals_used IN (1, 2)),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 20),
    pucks_used INTEGER NOT NULL DEFAULT 1
        CHECK (pucks_used BETWEEN 1 AND 12),
    sticks_used INTEGER NOT NULL DEFAULT 0
        CHECK (sticks_used >= 0 AND sticks_used <= guests),
    skates_used INTEGER NOT NULL DEFAULT 0
        CHECK (skates_used >= 0 AND skates_used <= guests),
    helmets_used INTEGER NOT NULL DEFAULT 0
        CHECK (helmets_used >= 0 AND helmets_used <= guests),
    gloves_used INTEGER NOT NULL DEFAULT 0
        CHECK (gloves_used >= 0 AND gloves_used <= guests),
    shin_guards_used INTEGER NOT NULL DEFAULT 0
        CHECK (shin_guards_used >= 0 AND shin_guards_used <= guests),
    keeper_kits_used INTEGER NOT NULL DEFAULT 0
        CHECK (keeper_kits_used BETWEEN 0 AND 4),
    puck_cents INTEGER NOT NULL DEFAULT 0 CHECK (puck_cents >= 0),
    stick_cents INTEGER NOT NULL DEFAULT 0 CHECK (stick_cents >= 0),
    skate_cents INTEGER NOT NULL DEFAULT 0 CHECK (skate_cents >= 0),
    helmet_cents INTEGER NOT NULL DEFAULT 0 CHECK (helmet_cents >= 0),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    shin_guard_cents INTEGER NOT NULL DEFAULT 0
        CHECK (shin_guard_cents >= 0),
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
    CHECK ((format = 'four-a-side' AND guests >= 10
            AND goals_used = 2)
        OR (format = 'three-a-side' AND guests >= 8
            AND goals_used = 2 AND period_minutes <= 15)
        OR (format = 'two-a-side' AND guests >= 6
            AND goals_used = 2 AND period_minutes <= 12)
        OR (format = 'goalie-practice' AND guests >= 1
            AND goals_used = 1 AND period_minutes <= 12
            AND keeper_kits_used <= 2)),
    CHECK (format != 'goalie-practice'
        OR purpose NOT IN ('match', 'tournament')),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (purpose NOT IN ('match', 'tournament') OR referee != ''),
    CHECK (purpose != 'tournament'
        OR (linesman != '' AND level != 'beginner')),
    CHECK (linesman = '' OR linesman != referee),
    CHECK (division != 'junior'
        OR (youngest_age >= 7 AND youngest_age < 18
            AND period_minutes <= 15)),
    CHECK (division != 'masters'
        OR youngest_age = 0 OR youngest_age >= 35),
    CHECK (youngest_age = 0 OR youngest_age >= 7),
    CHECK (youngest_age = 0 OR youngest_age >= 14 OR coach != ''),
    CHECK (youngest_age = 0 OR youngest_age >= 14
        OR period_minutes <= 12),
    CHECK (youngest_age = 0 OR youngest_age >= 18
        OR helmets_used >= guests),
    CHECK (purpose NOT IN ('match', 'tournament')
        OR (periods = 3 AND pucks_used >= 3
            AND keeper_kits_used >= 2 AND sticks_used >= guests
            AND skates_used >= guests AND helmets_used >= guests
            AND shin_guards_used >= guests)),
    CHECK (format != 'four-a-side' OR division != 'men'
        OR purpose NOT IN ('match', 'tournament')
        OR period_minutes = 20),
    CHECK (division != 'women'
        OR purpose NOT IN ('match', 'tournament')
        OR period_minutes <= 15),
    CHECK (body_checking = 0
        OR (format = 'four-a-side'
            AND purpose IN ('match', 'tournament')
            AND division IN ('men', 'mixed')
            AND level != 'beginner'
            AND (youngest_age = 0 OR youngest_age >= 18))),
    CHECK (extra_time_minutes = 0 OR purpose = 'tournament'),
    CHECK (penalty_shootout = 0
        OR (purpose = 'tournament' AND extra_time_minutes > 0))
);
CREATE INDEX roller_hockey_bookings_rink_window
    ON roller_hockey_bookings (rink_id, status, starts_at, ends_at);
CREATE INDEX roller_hockey_bookings_customer
    ON roller_hockey_bookings (customer_id, status);
        """,
    ),
)
