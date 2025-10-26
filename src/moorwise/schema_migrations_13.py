"""Append-only migrations 135 onwards.

Never edit a shipped migration; add the next one to the last chunk
module (or a new chunk) and keep versions contiguous from 1.
"""

from __future__ import annotations

MIGRATIONS_13: tuple[tuple[int, str], ...] = (
    (
        135,
        """
CREATE TABLE volleyball_courts (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL CHECK (kind IN ('indoor', 'beach', 'outdoor')),
    surface TEXT NOT NULL DEFAULT 'synthetic'
        CHECK (surface IN ('sprung-wood', 'synthetic', 'sand', 'acrylic')),
    net_height_cm INTEGER NOT NULL DEFAULT 243
        CHECK (net_height_cm IN (210, 224, 235, 243)),
    ceiling_cm INTEGER NOT NULL DEFAULT 0
        CHECK (ceiling_cm = 0 OR ceiling_cm BETWEEN 700 AND 1500),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 500),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    balls_available INTEGER NOT NULL DEFAULT 0
        CHECK (balls_available BETWEEN 0 AND 12),
    knee_pads INTEGER NOT NULL DEFAULT 0
        CHECK (knee_pads BETWEEN 0 AND 12),
    shoe_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (shoe_pairs BETWEEN 0 AND 12),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    knee_pad_cents INTEGER NOT NULL DEFAULT 0 CHECK (knee_pad_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK ((kind = 'indoor' AND surface IN ('sprung-wood', 'synthetic')
            AND ceiling_cm BETWEEN 700 AND 1500 AND floodlit = 0)
        OR (kind = 'beach' AND surface = 'sand' AND ceiling_cm = 0
            AND shoe_pairs = 0)
        OR (kind = 'outdoor' AND surface = 'acrylic' AND ceiling_cm = 0))
);
CREATE INDEX volleyball_courts_kind_status
    ON volleyball_courts (kind, status, code);
CREATE TABLE volleyball_bookings (
    id INTEGER PRIMARY KEY,
    court_id INTEGER NOT NULL REFERENCES volleyball_courts(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests > 0),
    format TEXT NOT NULL DEFAULT 'sixes'
        CHECK (format IN ('pairs', 'triples', 'fours', 'sixes')),
    purpose TEXT NOT NULL DEFAULT 'match'
        CHECK (purpose IN ('match', 'practice', 'coaching', 'tournament')),
    scoring TEXT NOT NULL DEFAULT 'rally-25'
        CHECK (scoring IN ('rally-25', 'rally-21', 'rally-15')),
    best_of INTEGER NOT NULL DEFAULT 3 CHECK (best_of IN (3, 5)),
    division TEXT NOT NULL DEFAULT 'men'
        CHECK (division IN ('men', 'women', 'mixed', 'junior')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced', 'all-levels')),
    coach TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 20),
    balls_used INTEGER NOT NULL DEFAULT 1
        CHECK (balls_used BETWEEN 1 AND 12),
    knee_pads_used INTEGER NOT NULL DEFAULT 0
        CHECK (knee_pads_used >= 0 AND knee_pads_used <= guests),
    shoes_used INTEGER NOT NULL DEFAULT 0
        CHECK (shoes_used >= 0 AND shoes_used <= guests),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    knee_pad_cents INTEGER NOT NULL DEFAULT 0 CHECK (knee_pad_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format = 'pairs' AND guests = 4)
        OR (format = 'triples' AND guests = 6)
        OR (format = 'fours' AND guests = 8)
        OR (format = 'sixes' AND guests = 12)),
    CHECK (best_of != 5 OR format = 'sixes'),
    CHECK (purpose NOT IN ('coaching', 'tournament') OR coach != ''),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (purpose != 'tournament' OR level != 'beginner'),
    CHECK (youngest_age = 0 OR youngest_age >= 8),
    CHECK (youngest_age = 0 OR youngest_age >= 14 OR coach != ''),
    CHECK (division != 'junior'
        OR (youngest_age >= 8 AND youngest_age < 18))
);
CREATE INDEX volleyball_bookings_court_window
    ON volleyball_bookings (court_id, status, starts_at, ends_at);
CREATE INDEX volleyball_bookings_customer
    ON volleyball_bookings (customer_id, status);
        """,
    ),
    (
        136,
        """
CREATE TABLE basketball_courts (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL CHECK (kind IN ('indoor', 'outdoor')),
    court_size TEXT NOT NULL DEFAULT 'full'
        CHECK (court_size IN ('full', 'half')),
    surface TEXT NOT NULL DEFAULT 'synthetic'
        CHECK (surface IN ('maple', 'synthetic', 'asphalt', 'concrete')),
    length_cm INTEGER NOT NULL CHECK (length_cm BETWEEN 1200 AND 3000),
    ceiling_cm INTEGER NOT NULL DEFAULT 0
        CHECK (ceiling_cm = 0 OR ceiling_cm BETWEEN 700 AND 1500),
    hoops INTEGER NOT NULL DEFAULT 2 CHECK (hoops IN (1, 2)),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 500),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    scoreboard INTEGER NOT NULL DEFAULT 0 CHECK (scoreboard IN (0, 1)),
    shot_clock INTEGER NOT NULL DEFAULT 0 CHECK (shot_clock IN (0, 1)),
    balls_available INTEGER NOT NULL DEFAULT 0
        CHECK (balls_available BETWEEN 0 AND 24),
    bib_sets INTEGER NOT NULL DEFAULT 0
        CHECK (bib_sets >= 0 AND bib_sets <= capacity),
    shoe_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (shoe_pairs >= 0 AND shoe_pairs <= capacity),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK ((court_size = 'full' AND capacity BETWEEN 10 AND 30
            AND length_cm BETWEEN 2400 AND 3000 AND hoops = 2)
        OR (court_size = 'half' AND capacity BETWEEN 6 AND 20
            AND length_cm BETWEEN 1200 AND 1600 AND hoops = 1)),
    CHECK ((kind = 'indoor' AND ceiling_cm BETWEEN 700 AND 1500
            AND floodlit = 0 AND surface IN ('maple', 'synthetic'))
        OR (kind = 'outdoor' AND ceiling_cm = 0
            AND surface IN ('synthetic', 'asphalt', 'concrete'))),
    CHECK (shot_clock = 0 OR scoreboard = 1)
);
CREATE INDEX basketball_courts_kind_status
    ON basketball_courts (kind, status, code);
CREATE TABLE basketball_bookings (
    id INTEGER PRIMARY KEY,
    court_id INTEGER NOT NULL REFERENCES basketball_courts(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 30),
    format TEXT NOT NULL DEFAULT '5v5'
        CHECK (format IN ('3x3', '5v5', 'shootaround')),
    purpose TEXT NOT NULL DEFAULT 'match'
        CHECK (purpose IN ('match', 'practice', 'coaching', 'tournament')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced', 'all-levels')),
    coach TEXT NOT NULL DEFAULT '',
    referee TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    ball_size TEXT NOT NULL DEFAULT 'men'
        CHECK (ball_size IN ('youth', 'women', 'men')),
    periods INTEGER NOT NULL DEFAULT 4 CHECK (periods BETWEEN 1 AND 4),
    period_minutes INTEGER NOT NULL DEFAULT 10
        CHECK (period_minutes IN (8, 10, 12)),
    hoops_used INTEGER NOT NULL DEFAULT 2 CHECK (hoops_used IN (1, 2)),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 20),
    balls_used INTEGER NOT NULL DEFAULT 1
        CHECK (balls_used BETWEEN 1 AND 12),
    bibs_used INTEGER NOT NULL DEFAULT 0
        CHECK (bibs_used >= 0 AND bibs_used <= guests),
    shoes_used INTEGER NOT NULL DEFAULT 0
        CHECK (shoes_used >= 0 AND shoes_used <= guests),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    bib_cents INTEGER NOT NULL DEFAULT 0 CHECK (bib_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format = '3x3' AND guests >= 6 AND hoops_used = 1)
        OR (format = '5v5' AND guests >= 10 AND hoops_used = 2)
        OR format = 'shootaround'),
    CHECK (format != 'shootaround'
        OR purpose NOT IN ('match', 'tournament')),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (purpose != 'tournament' OR referee != ''),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (purpose NOT IN ('match', 'tournament') OR periods = 4),
    CHECK (youngest_age = 0 OR youngest_age >= 5),
    CHECK (youngest_age = 0 OR youngest_age >= 12
        OR (ball_size = 'youth'
            AND (purpose NOT IN ('match', 'tournament') OR coach != ''))),
    CHECK (youngest_age = 0 OR youngest_age >= 14 OR ball_size != 'men')
);
CREATE INDEX basketball_bookings_court_window
    ON basketball_bookings (court_id, status, starts_at, ends_at);
CREATE INDEX basketball_bookings_customer
    ON basketball_bookings (customer_id, status);
        """,
    ),
    (
        137,
        """
CREATE TABLE golf_bays (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity BETWEEN 1 AND 6),
    kind TEXT NOT NULL CHECK (kind IN ('standard', 'premium', 'tour')),
    screen_width_cm INTEGER NOT NULL CHECK (screen_width_cm BETWEEN 250 AND 700),
    launch_monitors INTEGER NOT NULL DEFAULT 1
        CHECK (launch_monitors BETWEEN 1 AND 2),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 40),
    auto_tee INTEGER NOT NULL DEFAULT 0 CHECK (auto_tee IN (0, 1)),
    putting_green INTEGER NOT NULL DEFAULT 0 CHECK (putting_green IN (0, 1)),
    left_handed_sets INTEGER NOT NULL DEFAULT 0
        CHECK (left_handed_sets >= 0 AND left_handed_sets <= capacity),
    right_handed_sets INTEGER NOT NULL DEFAULT 0
        CHECK (right_handed_sets >= 0 AND right_handed_sets <= capacity),
    shoe_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (shoe_pairs >= 0 AND shoe_pairs <= capacity),
    ball_packs_available INTEGER NOT NULL DEFAULT 0
        CHECK (ball_packs_available BETWEEN 0 AND 48),
    club_cents INTEGER NOT NULL DEFAULT 0 CHECK (club_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    ball_pack_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_pack_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK ((kind = 'standard' AND screen_width_cm BETWEEN 250 AND 400
            AND launch_monitors = 1 AND auto_tee = 0 AND putting_green = 0)
        OR (kind = 'premium' AND screen_width_cm BETWEEN 350 AND 550
            AND putting_green = 0)
        OR (kind = 'tour' AND screen_width_cm BETWEEN 450 AND 700
            AND launch_monitors = 2))
);
CREATE INDEX golf_bays_kind_status
    ON golf_bays (kind, status, code);
CREATE TABLE golf_bookings (
    id INTEGER PRIMARY KEY,
    bay_id INTEGER NOT NULL REFERENCES golf_bays(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 6),
    format TEXT NOT NULL DEFAULT 'stroke-play'
        CHECK (format IN ('stroke-play', 'match-play', 'scramble', 'best-ball')),
    purpose TEXT NOT NULL DEFAULT 'round'
        CHECK (purpose IN ('round', 'practice', 'coaching', 'competition')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced', 'all-levels')),
    coach TEXT NOT NULL DEFAULT '',
    holes INTEGER NOT NULL DEFAULT 18 CHECK (holes IN (0, 9, 18)),
    tee TEXT NOT NULL DEFAULT 'regular'
        CHECK (tee IN ('championship', 'regular', 'forward')),
    slope_rating INTEGER NOT NULL DEFAULT 113
        CHECK (slope_rating = 0 OR slope_rating BETWEEN 55 AND 155),
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    left_handed_golfers INTEGER NOT NULL DEFAULT 0
        CHECK (left_handed_golfers >= 0 AND left_handed_golfers <= guests),
    left_club_sets_used INTEGER NOT NULL DEFAULT 0
        CHECK (left_club_sets_used >= 0
            AND left_club_sets_used <= left_handed_golfers),
    right_club_sets_used INTEGER NOT NULL DEFAULT 0
        CHECK (right_club_sets_used >= 0
            AND right_club_sets_used <= guests - left_handed_golfers),
    shoes_used INTEGER NOT NULL DEFAULT 0
        CHECK (shoes_used >= 0 AND shoes_used <= guests),
    ball_packs_used INTEGER NOT NULL DEFAULT 1
        CHECK (ball_packs_used BETWEEN 1 AND 48),
    auto_tee_used INTEGER NOT NULL DEFAULT 0 CHECK (auto_tee_used IN (0, 1)),
    putting_green_used INTEGER NOT NULL DEFAULT 0
        CHECK (putting_green_used IN (0, 1)),
    club_cents INTEGER NOT NULL DEFAULT 0 CHECK (club_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    ball_pack_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_pack_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (format NOT IN ('scramble', 'best-ball') OR guests >= 2),
    CHECK (format != 'match-play' OR guests IN (2, 4)),
    CHECK (purpose NOT IN ('round', 'competition') OR holes IN (9, 18)),
    CHECK (purpose != 'practice' OR holes = 0),
    CHECK (purpose != 'coaching' OR (coach != '' AND holes != 18)),
    CHECK ((purpose IN ('round', 'competition')
            AND slope_rating BETWEEN 55 AND 155)
        OR (purpose NOT IN ('round', 'competition') AND slope_rating = 0)),
    CHECK (level != 'beginner'
        OR (tee != 'championship' AND slope_rating <= 125)),
    CHECK (youngest_age = 0 OR youngest_age >= 6),
    CHECK (youngest_age = 0 OR youngest_age >= 12 OR coach != '')
);
CREATE INDEX golf_bookings_bay_window
    ON golf_bookings (bay_id, status, starts_at, ends_at);
CREATE INDEX golf_bookings_customer
    ON golf_bookings (customer_id, status);
        """,
    ),
)
