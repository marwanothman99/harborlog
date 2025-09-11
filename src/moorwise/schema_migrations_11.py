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
    (
        126,
        """
CREATE TABLE spinning_studios (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL CHECK (kind IN ('rhythm', 'endurance', 'mixed')),
    bikes INTEGER NOT NULL CHECK (bikes >= 1 AND bikes <= capacity),
    screens INTEGER NOT NULL DEFAULT 0 CHECK (screens BETWEEN 0 AND 12),
    fans INTEGER NOT NULL DEFAULT 0
        CHECK (fans >= 0 AND fans <= capacity),
    heart_monitors INTEGER NOT NULL DEFAULT 0
        CHECK (heart_monitors >= 0 AND heart_monitors <= capacity),
    shoe_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (shoe_pairs >= 0 AND shoe_pairs <= capacity),
    monitor_cents INTEGER NOT NULL DEFAULT 0 CHECK (monitor_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK ((kind = 'rhythm' AND screens >= 1)
        OR (kind = 'endurance' AND fans >= 1)
        OR (kind = 'mixed' AND screens >= 1 AND fans >= 1))
);
CREATE INDEX spinning_studios_kind_status
    ON spinning_studios (kind, status, code);
CREATE TABLE spinning_bookings (
    id INTEGER PRIMARY KEY,
    studio_id INTEGER NOT NULL REFERENCES spinning_studios(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests > 0),
    style TEXT NOT NULL DEFAULT 'recovery'
        CHECK (style IN ('rhythm', 'endurance', 'hiit', 'recovery')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced', 'all-levels')),
    instructor TEXT NOT NULL DEFAULT '',
    bikes_used INTEGER NOT NULL CHECK (bikes_used = guests),
    monitors_used INTEGER NOT NULL DEFAULT 0
        CHECK (monitors_used >= 0 AND monitors_used <= guests),
    shoes_used INTEGER NOT NULL DEFAULT 0
        CHECK (shoes_used >= 0 AND shoes_used <= guests),
    monitor_cents INTEGER NOT NULL DEFAULT 0 CHECK (monitor_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (style != 'hiit' OR level != 'beginner'),
    CHECK (level != 'advanced' OR instructor != '')
);
CREATE INDEX spinning_bookings_studio_window
    ON spinning_bookings (studio_id, status, starts_at, ends_at);
CREATE INDEX spinning_bookings_customer
    ON spinning_bookings (customer_id, status);
        """,
    ),
    (
        127,
        """
CREATE TABLE squash_courts (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL CHECK (kind IN ('singles', 'doubles')),
    width_cm INTEGER NOT NULL CHECK (width_cm BETWEEN 600 AND 850),
    back_wall TEXT NOT NULL DEFAULT 'plaster'
        CHECK (back_wall IN ('glass', 'plaster')),
    floor TEXT NOT NULL DEFAULT 'maple'
        CHECK (floor IN ('maple', 'synthetic')),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 100),
    air_conditioned INTEGER NOT NULL DEFAULT 0
        CHECK (air_conditioned IN (0, 1)),
    racket_sets INTEGER NOT NULL DEFAULT 0
        CHECK (racket_sets BETWEEN 0 AND 4),
    eyewear_sets INTEGER NOT NULL DEFAULT 0
        CHECK (eyewear_sets BETWEEN 0 AND 4),
    balls_available INTEGER NOT NULL DEFAULT 0
        CHECK (balls_available BETWEEN 0 AND 12),
    racket_cents INTEGER NOT NULL DEFAULT 0 CHECK (racket_cents >= 0),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    eyewear_cents INTEGER NOT NULL DEFAULT 0 CHECK (eyewear_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK ((kind = 'singles' AND width_cm BETWEEN 600 AND 680)
        OR (kind = 'doubles' AND width_cm BETWEEN 760 AND 850)),
    CHECK (back_wall != 'glass' OR spectator_seats >= 1)
);
CREATE INDEX squash_courts_kind_status
    ON squash_courts (kind, status, code);
CREATE TABLE squash_bookings (
    id INTEGER PRIMARY KEY,
    court_id INTEGER NOT NULL REFERENCES squash_courts(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests > 0),
    format TEXT NOT NULL DEFAULT 'singles'
        CHECK (format IN ('singles', 'doubles')),
    purpose TEXT NOT NULL DEFAULT 'match'
        CHECK (purpose IN ('match', 'practice', 'coaching')),
    scoring TEXT NOT NULL DEFAULT 'par-11'
        CHECK (scoring IN ('par-11', 'english-9')),
    best_of INTEGER NOT NULL DEFAULT 5 CHECK (best_of IN (3, 5)),
    coach TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    rackets_used INTEGER NOT NULL DEFAULT 0
        CHECK (rackets_used >= 0 AND rackets_used <= guests),
    balls_used INTEGER NOT NULL DEFAULT 1
        CHECK (balls_used BETWEEN 1 AND 12),
    eyewear_used INTEGER NOT NULL DEFAULT 0
        CHECK (eyewear_used >= 0 AND eyewear_used <= guests),
    racket_cents INTEGER NOT NULL DEFAULT 0 CHECK (racket_cents >= 0),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    eyewear_cents INTEGER NOT NULL DEFAULT 0 CHECK (eyewear_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format = 'singles' AND guests = 2)
        OR (format = 'doubles' AND guests = 4)),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (youngest_age = 0 OR youngest_age >= 19 OR eyewear_used = guests)
);
CREATE INDEX squash_bookings_court_window
    ON squash_bookings (court_id, status, starts_at, ends_at);
CREATE INDEX squash_bookings_customer
    ON squash_bookings (customer_id, status);
        """,
    ),
    (
        128,
        """
CREATE TABLE martial_arts_studios (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL
        CHECK (kind IN ('tatami', 'ring', 'cage', 'mixed')),
    mat_area_sqm INTEGER NOT NULL CHECK (mat_area_sqm BETWEEN 10 AND 500),
    heavy_bags INTEGER NOT NULL DEFAULT 0
        CHECK (heavy_bags >= 0 AND heavy_bags <= capacity),
    glove_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (glove_pairs >= 0 AND glove_pairs <= capacity),
    shin_guard_sets INTEGER NOT NULL DEFAULT 0
        CHECK (shin_guard_sets >= 0 AND shin_guard_sets <= capacity),
    allows_sparring INTEGER NOT NULL DEFAULT 0
        CHECK (allows_sparring IN (0, 1)),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    shin_guard_cents INTEGER NOT NULL DEFAULT 0 CHECK (shin_guard_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK (kind NOT IN ('tatami', 'mixed') OR mat_area_sqm >= 30),
    CHECK (kind NOT IN ('ring', 'cage', 'mixed') OR heavy_bags >= 1),
    CHECK (kind != 'cage' OR allows_sparring = 1),
    CHECK (allows_sparring = 0 OR (glove_pairs >= 1 AND shin_guard_sets >= 1))
);
CREATE INDEX martial_arts_studios_kind_status
    ON martial_arts_studios (kind, status, code);
CREATE TABLE martial_arts_bookings (
    id INTEGER PRIMARY KEY,
    studio_id INTEGER NOT NULL REFERENCES martial_arts_studios(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests > 0),
    discipline TEXT NOT NULL DEFAULT 'karate'
        CHECK (discipline IN ('karate', 'judo', 'taekwondo', 'boxing',
            'muay-thai', 'jiu-jitsu', 'aikido', 'kung-fu', 'mma')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced', 'all-levels')),
    instructor TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    sparring INTEGER NOT NULL DEFAULT 0 CHECK (sparring IN (0, 1)),
    bags_used INTEGER NOT NULL DEFAULT 0
        CHECK (bags_used >= 0 AND bags_used <= guests),
    gloves_used INTEGER NOT NULL DEFAULT 0
        CHECK (gloves_used >= 0 AND gloves_used <= guests),
    shin_guards_used INTEGER NOT NULL DEFAULT 0
        CHECK (shin_guards_used >= 0 AND shin_guards_used <= guests),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    shin_guard_cents INTEGER NOT NULL DEFAULT 0 CHECK (shin_guard_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (level != 'advanced' OR instructor != ''),
    CHECK (sparring = 0 OR (level != 'beginner' AND instructor != ''
        AND gloves_used = guests AND shin_guards_used = guests)),
    CHECK (youngest_age = 0 OR youngest_age >= 5),
    CHECK (sparring = 0 OR youngest_age = 0 OR youngest_age >= 12)
);
CREATE INDEX martial_arts_bookings_studio_window
    ON martial_arts_bookings (studio_id, status, starts_at, ends_at);
CREATE INDEX martial_arts_bookings_customer
    ON martial_arts_bookings (customer_id, status);
        """,
    ),
    (
        129,
        """
CREATE TABLE boxing_rings (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL
        CHECK (kind IN ('competition', 'training', 'fitness')),
    size_cm INTEGER NOT NULL CHECK (size_cm BETWEEN 300 AND 610),
    ropes INTEGER NOT NULL DEFAULT 4 CHECK (ropes BETWEEN 3 AND 4),
    glove_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (glove_pairs >= 0 AND glove_pairs <= capacity),
    headgear_sets INTEGER NOT NULL DEFAULT 0
        CHECK (headgear_sets >= 0 AND headgear_sets <= capacity),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    headgear_cents INTEGER NOT NULL DEFAULT 0 CHECK (headgear_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK ((kind = 'competition' AND size_cm BETWEEN 500 AND 610
            AND ropes = 4)
        OR (kind = 'training' AND size_cm BETWEEN 400 AND 499)
        OR (kind = 'fitness' AND size_cm BETWEEN 300 AND 399))
);
CREATE INDEX boxing_rings_kind_status
    ON boxing_rings (kind, status, code);
CREATE TABLE boxing_bookings (
    id INTEGER PRIMARY KEY,
    ring_id INTEGER NOT NULL REFERENCES boxing_rings(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests > 0),
    format TEXT NOT NULL DEFAULT 'technical'
        CHECK (format IN ('sparring', 'bout', 'technical', 'fitness')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced', 'all-levels')),
    coach TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    rounds INTEGER NOT NULL DEFAULT 1 CHECK (rounds BETWEEN 1 AND 12),
    gloves_used INTEGER NOT NULL DEFAULT 0
        CHECK (gloves_used >= 0 AND gloves_used <= guests),
    headgear_used INTEGER NOT NULL DEFAULT 0
        CHECK (headgear_used >= 0 AND headgear_used <= guests),
    glove_cents INTEGER NOT NULL DEFAULT 0 CHECK (glove_cents >= 0),
    headgear_cents INTEGER NOT NULL DEFAULT 0 CHECK (headgear_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (format NOT IN ('sparring', 'bout')
        OR (coach != '' AND gloves_used = guests
            AND headgear_used = guests)),
    CHECK (format != 'bout' OR (guests = 2 AND level != 'beginner')),
    CHECK (format != 'fitness' OR headgear_used = 0)
);
CREATE INDEX boxing_bookings_ring_window
    ON boxing_bookings (ring_id, status, starts_at, ends_at);
CREATE INDEX boxing_bookings_customer
    ON boxing_bookings (customer_id, status);
        """,
    ),
)
