"""Append-only migrations 145 onwards.

Never edit a shipped migration; add the next one to the last chunk
module (or a new chunk) and keep versions contiguous from 1.
"""

from __future__ import annotations

MIGRATIONS_16: tuple[tuple[int, str], ...] = (
    (
        145,
        """
CREATE TABLE rugby_pitches (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL CHECK (kind IN ('union', 'league', 'sevens')),
    surface TEXT NOT NULL DEFAULT 'grass'
        CHECK (surface IN ('grass', 'hybrid', 'artificial')),
    length_cm INTEGER NOT NULL CHECK (length_cm BETWEEN 6000 AND 10000),
    width_cm INTEGER NOT NULL CHECK (width_cm BETWEEN 4500 AND 7000),
    posts INTEGER NOT NULL DEFAULT 2 CHECK (posts IN (1, 2)),
    changing_rooms INTEGER NOT NULL DEFAULT 0
        CHECK (changing_rooms BETWEEN 0 AND 8),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 2000),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    scoreboard INTEGER NOT NULL DEFAULT 0 CHECK (scoreboard IN (0, 1)),
    padded_posts INTEGER NOT NULL DEFAULT 0
        CHECK (padded_posts IN (0, 1)),
    balls_available INTEGER NOT NULL DEFAULT 0
        CHECK (balls_available BETWEEN 0 AND 24),
    bib_sets INTEGER NOT NULL DEFAULT 0
        CHECK (bib_sets >= 0 AND bib_sets <= capacity),
    headguards INTEGER NOT NULL DEFAULT 0
        CHECK (headguards >= 0 AND headguards <= capacity),
    mouthguards INTEGER NOT NULL DEFAULT 0
        CHECK (mouthguards >= 0 AND mouthguards <= capacity),
    boot_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (boot_pairs >= 0 AND boot_pairs <= capacity),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
    headguard_cents INTEGER NOT NULL DEFAULT 0
        CHECK (headguard_cents >= 0),
    mouthguard_cents INTEGER NOT NULL DEFAULT 0
        CHECK (mouthguard_cents >= 0),
    boot_cents INTEGER NOT NULL DEFAULT 0 CHECK (boot_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK ((kind = 'union' AND capacity BETWEEN 30 AND 46
            AND length_cm BETWEEN 9400 AND 10000
            AND width_cm BETWEEN 6800 AND 7000 AND posts = 2)
        OR (kind = 'league' AND capacity BETWEEN 26 AND 40
            AND length_cm BETWEEN 8800 AND 10000
            AND width_cm BETWEEN 6400 AND 6700 AND posts = 2)
        OR (kind = 'sevens' AND capacity BETWEEN 14 AND 28
            AND length_cm BETWEEN 6000 AND 8000
            AND width_cm BETWEEN 4500 AND 6000))
);
CREATE INDEX rugby_pitches_kind_status
    ON rugby_pitches (kind, status, code);
CREATE TABLE rugby_bookings (
    id INTEGER PRIMARY KEY,
    pitch_id INTEGER NOT NULL REFERENCES rugby_pitches(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 46),
    format TEXT NOT NULL DEFAULT '15s'
        CHECK (format IN ('15s', '13s', '10s', '7s', 'touch')),
    purpose TEXT NOT NULL DEFAULT 'match'
        CHECK (purpose IN ('match', 'practice', 'coaching', 'tournament')),
    division TEXT NOT NULL DEFAULT 'mixed'
        CHECK (division IN ('men', 'women', 'mixed', 'junior')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced', 'all-levels')),
    coach TEXT NOT NULL DEFAULT '',
    referee TEXT NOT NULL DEFAULT '',
    touch_judge TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    ball_size TEXT NOT NULL DEFAULT 'size-5'
        CHECK (ball_size IN ('size-3', 'size-4', 'size-5')),
    halves INTEGER NOT NULL DEFAULT 2 CHECK (halves BETWEEN 1 AND 4),
    half_minutes INTEGER NOT NULL DEFAULT 40
        CHECK (half_minutes IN (7, 10, 15, 20, 25, 30, 35, 40)),
    scrums TEXT NOT NULL DEFAULT 'contested'
        CHECK (scrums IN ('contested', 'uncontested', 'none')),
    lineouts_used INTEGER NOT NULL DEFAULT 1
        CHECK (lineouts_used IN (0, 1)),
    posts_used INTEGER NOT NULL DEFAULT 2
        CHECK (posts_used BETWEEN 0 AND 2),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 30),
    balls_used INTEGER NOT NULL DEFAULT 1
        CHECK (balls_used BETWEEN 1 AND 12),
    bibs_used INTEGER NOT NULL DEFAULT 0
        CHECK (bibs_used >= 0 AND bibs_used <= guests),
    headguards_used INTEGER NOT NULL DEFAULT 0
        CHECK (headguards_used >= 0 AND headguards_used <= guests),
    mouthguards_used INTEGER NOT NULL DEFAULT 0
        CHECK (mouthguards_used >= 0 AND mouthguards_used <= guests),
    boots_used INTEGER NOT NULL DEFAULT 0
        CHECK (boots_used >= 0 AND boots_used <= guests),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
    headguard_cents INTEGER NOT NULL DEFAULT 0
        CHECK (headguard_cents >= 0),
    mouthguard_cents INTEGER NOT NULL DEFAULT 0
        CHECK (mouthguard_cents >= 0),
    boot_cents INTEGER NOT NULL DEFAULT 0 CHECK (boot_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format = '15s' AND guests >= 30
            AND half_minutes IN (30, 35, 40))
        OR (format = '13s' AND guests >= 26
            AND half_minutes IN (30, 35, 40) AND lineouts_used = 0)
        OR (format = '10s' AND guests >= 20
            AND half_minutes IN (10, 15))
        OR (format = '7s' AND guests >= 14
            AND half_minutes IN (7, 10))
        OR (format = 'touch' AND guests >= 10
            AND half_minutes IN (15, 20) AND scrums = 'none'
            AND lineouts_used = 0 AND posts_used = 0)),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (purpose NOT IN ('match', 'tournament') OR referee != ''),
    CHECK (purpose != 'tournament'
        OR (touch_judge != '' AND level != 'beginner')),
    CHECK (touch_judge = '' OR touch_judge != referee),
    CHECK (scrums != 'contested' OR level != 'beginner'),
    CHECK (scrums != 'contested' OR coach != '' OR referee != ''),
    CHECK (lineouts_used = 0 OR level != 'beginner'),
    CHECK (division != 'junior'
        OR (youngest_age >= 6 AND youngest_age < 18)),
    CHECK (youngest_age = 0 OR youngest_age >= 6),
    CHECK (youngest_age = 0 OR youngest_age >= 10 OR ball_size = 'size-3'),
    CHECK (youngest_age < 10 OR youngest_age >= 15 OR ball_size = 'size-4'),
    CHECK (youngest_age < 15 OR ball_size = 'size-5'),
    CHECK (youngest_age = 0 OR youngest_age >= 14
        OR purpose NOT IN ('match', 'tournament') OR coach != ''),
    CHECK (scrums != 'contested'
        OR youngest_age = 0 OR youngest_age >= 13),
    CHECK (purpose NOT IN ('match', 'tournament') OR halves = 2),
    CHECK (youngest_age = 0 OR youngest_age >= 16 OR half_minutes <= 30),
    CHECK (format = 'touch' OR purpose NOT IN ('match', 'tournament')
        OR posts_used = 2)
);
CREATE INDEX rugby_bookings_pitch_window
    ON rugby_bookings (pitch_id, status, starts_at, ends_at);
CREATE INDEX rugby_bookings_customer
    ON rugby_bookings (customer_id, status);
        """,
    ),
)
