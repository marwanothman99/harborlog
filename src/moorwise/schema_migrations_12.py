"""Append-only migrations 130-134.

Never edit a shipped migration; add the next one to the last chunk
module (or a new chunk) and keep versions contiguous from 1.
"""

from __future__ import annotations

MIGRATIONS_12: tuple[tuple[int, str], ...] = (
    (
        130,
        """
CREATE TABLE rowing_studios (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL CHECK (kind IN ('air', 'water', 'mixed')),
    air_ergs INTEGER NOT NULL DEFAULT 0
        CHECK (air_ergs >= 0 AND air_ergs <= capacity),
    water_ergs INTEGER NOT NULL DEFAULT 0
        CHECK (water_ergs >= 0 AND water_ergs <= capacity),
    sliders INTEGER NOT NULL DEFAULT 0
        CHECK (sliders >= 0 AND sliders <= air_ergs + water_ergs),
    screens INTEGER NOT NULL DEFAULT 0 CHECK (screens BETWEEN 0 AND 12),
    heart_monitors INTEGER NOT NULL DEFAULT 0
        CHECK (heart_monitors >= 0 AND heart_monitors <= capacity),
    seat_pads INTEGER NOT NULL DEFAULT 0
        CHECK (seat_pads >= 0 AND seat_pads <= capacity),
    monitor_cents INTEGER NOT NULL DEFAULT 0 CHECK (monitor_cents >= 0),
    seat_pad_cents INTEGER NOT NULL DEFAULT 0 CHECK (seat_pad_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK (air_ergs + water_ergs BETWEEN 1 AND capacity),
    CHECK ((kind = 'air' AND water_ergs = 0 AND air_ergs >= 1)
        OR (kind = 'water' AND air_ergs = 0 AND water_ergs >= 1)
        OR (kind = 'mixed' AND air_ergs >= 1 AND water_ergs >= 1))
);
CREATE INDEX rowing_studios_kind_status
    ON rowing_studios (kind, status, code);
CREATE TABLE rowing_bookings (
    id INTEGER PRIMARY KEY,
    studio_id INTEGER NOT NULL REFERENCES rowing_studios(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests > 0),
    format TEXT NOT NULL DEFAULT 'steady'
        CHECK (format IN ('steady', 'intervals', 'test', 'race', 'technique')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced', 'all-levels')),
    coach TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    target_rate_spm INTEGER NOT NULL DEFAULT 0
        CHECK (target_rate_spm BETWEEN 0 AND 42),
    target_split_seconds INTEGER NOT NULL DEFAULT 0
        CHECK (target_split_seconds BETWEEN 0 AND 240),
    ergs_used INTEGER NOT NULL CHECK (ergs_used = guests),
    sliders_used INTEGER NOT NULL DEFAULT 0
        CHECK (sliders_used >= 0 AND sliders_used <= guests),
    monitors_used INTEGER NOT NULL DEFAULT 0
        CHECK (monitors_used >= 0 AND monitors_used <= guests),
    seat_pads_used INTEGER NOT NULL DEFAULT 0
        CHECK (seat_pads_used >= 0 AND seat_pads_used <= guests),
    monitor_cents INTEGER NOT NULL DEFAULT 0 CHECK (monitor_cents >= 0),
    seat_pad_cents INTEGER NOT NULL DEFAULT 0 CHECK (seat_pad_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (youngest_age = 0 OR youngest_age >= 10),
    CHECK (target_rate_spm = 0 OR target_rate_spm >= 14),
    CHECK (format != 'steady' OR target_rate_spm <= 24),
    CHECK (format != 'intervals'
        OR target_rate_spm = 0 OR target_rate_spm >= 24),
    CHECK (format != 'race'
        OR (target_rate_spm = 0 OR target_rate_spm >= 28)),
    CHECK ((format IN ('test', 'race')
            AND target_split_seconds BETWEEN 70 AND 240)
        OR (format NOT IN ('test', 'race') AND target_split_seconds = 0)),
    CHECK (format != 'race'
        OR (guests >= 2 AND level != 'beginner' AND coach != '')),
    CHECK (format != 'technique' OR coach != ''),
    CHECK (level != 'advanced' OR coach != '')
);
CREATE INDEX rowing_bookings_studio_window
    ON rowing_bookings (studio_id, status, starts_at, ends_at);
CREATE INDEX rowing_bookings_customer
    ON rowing_bookings (customer_id, status);
        """,
    ),
    (
        131,
        """
CREATE TABLE archery_ranges (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL CHECK (kind IN ('indoor', 'outdoor', 'field')),
    lanes INTEGER NOT NULL CHECK (lanes BETWEEN 1 AND 24 AND lanes <= capacity),
    max_distance_m INTEGER NOT NULL CHECK (max_distance_m BETWEEN 10 AND 90),
    target_faces INTEGER NOT NULL DEFAULT 0
        CHECK (target_faces BETWEEN 0 AND 48),
    bow_sets INTEGER NOT NULL DEFAULT 0
        CHECK (bow_sets >= 0 AND bow_sets <= capacity),
    arm_guard_sets INTEGER NOT NULL DEFAULT 0
        CHECK (arm_guard_sets >= 0 AND arm_guard_sets <= capacity),
    floodlit INTEGER NOT NULL DEFAULT 0 CHECK (floodlit IN (0, 1)),
    bow_cents INTEGER NOT NULL DEFAULT 0 CHECK (bow_cents >= 0),
    arm_guard_cents INTEGER NOT NULL DEFAULT 0 CHECK (arm_guard_cents >= 0),
    face_cents INTEGER NOT NULL DEFAULT 0 CHECK (face_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK ((kind = 'indoor' AND max_distance_m BETWEEN 10 AND 25
            AND floodlit = 0)
        OR (kind = 'field' AND max_distance_m BETWEEN 20 AND 60)
        OR (kind = 'outdoor' AND max_distance_m BETWEEN 30 AND 90))
);
CREATE INDEX archery_ranges_kind_status
    ON archery_ranges (kind, status, code);
CREATE TABLE archery_bookings (
    id INTEGER PRIMARY KEY,
    range_id INTEGER NOT NULL REFERENCES archery_ranges(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests BETWEEN 1 AND 64),
    discipline TEXT NOT NULL DEFAULT 'recurve'
        CHECK (discipline IN ('recurve', 'compound', 'barebow', 'longbow')),
    purpose TEXT NOT NULL DEFAULT 'practice'
        CHECK (purpose IN ('practice', 'coaching', 'competition')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced', 'all-levels')),
    instructor TEXT NOT NULL DEFAULT '',
    distance_m INTEGER NOT NULL DEFAULT 18 CHECK (distance_m BETWEEN 5 AND 90),
    lanes_used INTEGER NOT NULL DEFAULT 1
        CHECK (lanes_used >= 1 AND lanes_used <= guests),
    bows_used INTEGER NOT NULL DEFAULT 0
        CHECK (bows_used >= 0 AND bows_used <= guests),
    arm_guards_used INTEGER NOT NULL DEFAULT 0
        CHECK (arm_guards_used >= 0 AND arm_guards_used <= guests),
    faces_used INTEGER NOT NULL DEFAULT 1
        CHECK (faces_used >= 0 AND faces_used <= lanes_used),
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    bow_cents INTEGER NOT NULL DEFAULT 0 CHECK (bow_cents >= 0),
    arm_guard_cents INTEGER NOT NULL DEFAULT 0 CHECK (arm_guard_cents >= 0),
    face_cents INTEGER NOT NULL DEFAULT 0 CHECK (face_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (level != 'beginner' OR distance_m <= 30),
    CHECK (youngest_age = 0 OR youngest_age >= 8),
    CHECK (purpose = 'practice' OR instructor != ''),
    CHECK (level != 'beginner'
        OR (instructor != '' AND arm_guards_used = guests)),
    CHECK (youngest_age = 0 OR youngest_age >= 12 OR instructor != '')
);
CREATE INDEX archery_bookings_range_window
    ON archery_bookings (range_id, status, starts_at, ends_at);
CREATE INDEX archery_bookings_customer
    ON archery_bookings (customer_id, status);
        """,
    ),
    (
        132,
        """
CREATE TABLE badminton_courts (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL CHECK (kind IN ('indoor', 'outdoor')),
    surface TEXT NOT NULL DEFAULT 'synthetic'
        CHECK (surface IN ('sprung-wood', 'synthetic', 'acrylic')),
    ceiling_cm INTEGER NOT NULL DEFAULT 0
        CHECK (ceiling_cm = 0 OR ceiling_cm BETWEEN 760 AND 1500),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 200),
    air_conditioned INTEGER NOT NULL DEFAULT 0
        CHECK (air_conditioned IN (0, 1)),
    racket_sets INTEGER NOT NULL DEFAULT 0
        CHECK (racket_sets BETWEEN 0 AND 4),
    shoe_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (shoe_pairs BETWEEN 0 AND 4),
    shuttles_available INTEGER NOT NULL DEFAULT 0
        CHECK (shuttles_available BETWEEN 0 AND 24),
    racket_cents INTEGER NOT NULL DEFAULT 0 CHECK (racket_cents >= 0),
    shuttle_cents INTEGER NOT NULL DEFAULT 0 CHECK (shuttle_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK ((kind = 'indoor' AND ceiling_cm BETWEEN 760 AND 1500)
        OR (kind = 'outdoor' AND ceiling_cm = 0
            AND air_conditioned = 0 AND surface != 'sprung-wood'))
);
CREATE INDEX badminton_courts_kind_status
    ON badminton_courts (kind, status, code);
CREATE TABLE badminton_bookings (
    id INTEGER PRIMARY KEY,
    court_id INTEGER NOT NULL REFERENCES badminton_courts(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests > 0),
    format TEXT NOT NULL DEFAULT 'singles'
        CHECK (format IN ('singles', 'doubles', 'mixed-doubles')),
    purpose TEXT NOT NULL DEFAULT 'match'
        CHECK (purpose IN ('match', 'practice', 'coaching')),
    scoring TEXT NOT NULL DEFAULT 'rally-21'
        CHECK (scoring IN ('rally-21', 'rally-15')),
    best_of INTEGER NOT NULL DEFAULT 3 CHECK (best_of IN (3, 5)),
    coach TEXT NOT NULL DEFAULT '',
    shuttle_type TEXT NOT NULL DEFAULT 'nylon'
        CHECK (shuttle_type IN ('feather', 'nylon')),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 15),
    rackets_used INTEGER NOT NULL DEFAULT 0
        CHECK (rackets_used >= 0 AND rackets_used <= guests),
    shuttles_used INTEGER NOT NULL DEFAULT 1
        CHECK (shuttles_used BETWEEN 1 AND 24),
    shoes_used INTEGER NOT NULL DEFAULT 0
        CHECK (shoes_used >= 0 AND shoes_used <= guests),
    racket_cents INTEGER NOT NULL DEFAULT 0 CHECK (racket_cents >= 0),
    shuttle_cents INTEGER NOT NULL DEFAULT 0 CHECK (shuttle_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format = 'singles' AND guests = 2)
        OR (format != 'singles' AND guests = 4)),
    CHECK (purpose != 'coaching' OR coach != '')
);
CREATE INDEX badminton_bookings_court_window
    ON badminton_bookings (court_id, status, starts_at, ends_at);
CREATE INDEX badminton_bookings_customer
    ON badminton_bookings (customer_id, status);
        """,
    ),
    (
        133,
        """
CREATE TABLE fencing_halls (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL
        CHECK (kind IN ('foil', 'epee', 'sabre', 'mixed')),
    pistes INTEGER NOT NULL CHECK (pistes BETWEEN 1 AND 12),
    floor TEXT NOT NULL DEFAULT 'sprung'
        CHECK (floor IN ('sprung', 'metal', 'vinyl')),
    electric INTEGER NOT NULL DEFAULT 0 CHECK (electric IN (0, 1)),
    scoring_boxes INTEGER NOT NULL DEFAULT 0
        CHECK (scoring_boxes >= 0 AND scoring_boxes <= pistes),
    mask_sets INTEGER NOT NULL DEFAULT 0
        CHECK (mask_sets >= 0 AND mask_sets <= capacity),
    jacket_sets INTEGER NOT NULL DEFAULT 0
        CHECK (jacket_sets >= 0 AND jacket_sets <= capacity),
    weapon_sets INTEGER NOT NULL DEFAULT 0
        CHECK (weapon_sets >= 0 AND weapon_sets <= capacity),
    mask_cents INTEGER NOT NULL DEFAULT 0 CHECK (mask_cents >= 0),
    jacket_cents INTEGER NOT NULL DEFAULT 0 CHECK (jacket_cents >= 0),
    weapon_cents INTEGER NOT NULL DEFAULT 0 CHECK (weapon_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK (capacity <= 2 * pistes),
    CHECK (scoring_boxes = 0 OR electric = 1)
);
CREATE INDEX fencing_halls_kind_status
    ON fencing_halls (kind, status, code);
CREATE TABLE fencing_bookings (
    id INTEGER PRIMARY KEY,
    hall_id INTEGER NOT NULL REFERENCES fencing_halls(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests > 0),
    weapon TEXT NOT NULL DEFAULT 'foil'
        CHECK (weapon IN ('foil', 'epee', 'sabre')),
    format TEXT NOT NULL DEFAULT 'training'
        CHECK (format IN ('bout', 'lesson', 'training', 'tournament')),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced', 'all-levels')),
    coach TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    pistes_used INTEGER NOT NULL DEFAULT 1
        CHECK (pistes_used BETWEEN 1 AND 12),
    scoring_boxes_used INTEGER NOT NULL DEFAULT 0
        CHECK (scoring_boxes_used >= 0
            AND scoring_boxes_used <= pistes_used),
    masks_used INTEGER NOT NULL DEFAULT 0
        CHECK (masks_used >= 0 AND masks_used <= guests),
    jackets_used INTEGER NOT NULL DEFAULT 0
        CHECK (jackets_used >= 0 AND jackets_used <= guests),
    weapons_used INTEGER NOT NULL DEFAULT 0
        CHECK (weapons_used >= 0 AND weapons_used <= guests),
    mask_cents INTEGER NOT NULL DEFAULT 0 CHECK (mask_cents >= 0),
    jacket_cents INTEGER NOT NULL DEFAULT 0 CHECK (jacket_cents >= 0),
    weapon_cents INTEGER NOT NULL DEFAULT 0 CHECK (weapon_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK (2 * pistes_used >= guests),
    CHECK (format != 'bout'
        OR (guests = 2 AND masks_used = guests AND jackets_used = guests)),
    CHECK (format != 'tournament' OR guests >= 4),
    CHECK (format NOT IN ('lesson', 'tournament') OR coach != ''),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (youngest_age = 0 OR youngest_age >= 7),
    CHECK (weapon != 'sabre' OR youngest_age = 0 OR youngest_age >= 10)
);
CREATE INDEX fencing_bookings_hall_window
    ON fencing_bookings (hall_id, status, starts_at, ends_at);
CREATE INDEX fencing_bookings_customer
    ON fencing_bookings (customer_id, status);
        """,
    ),
    (
        134,
        """
CREATE TABLE table_tennis_halls (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    kind TEXT NOT NULL CHECK (kind IN ('indoor', 'outdoor')),
    floor TEXT NOT NULL DEFAULT 'synthetic'
        CHECK (floor IN ('sprung-wood', 'synthetic', 'concrete')),
    tables INTEGER NOT NULL DEFAULT 1 CHECK (tables BETWEEN 1 AND 12),
    spectator_seats INTEGER NOT NULL DEFAULT 0
        CHECK (spectator_seats BETWEEN 0 AND 300),
    air_conditioned INTEGER NOT NULL DEFAULT 0
        CHECK (air_conditioned IN (0, 1)),
    bat_sets INTEGER NOT NULL DEFAULT 0
        CHECK (bat_sets >= 0 AND bat_sets <= capacity),
    shoe_pairs INTEGER NOT NULL DEFAULT 0
        CHECK (shoe_pairs >= 0 AND shoe_pairs <= capacity),
    balls_available INTEGER NOT NULL DEFAULT 0
        CHECK (balls_available BETWEEN 0 AND 72),
    robots INTEGER NOT NULL DEFAULT 0
        CHECK (robots >= 0 AND robots <= tables),
    bat_cents INTEGER NOT NULL DEFAULT 0 CHECK (bat_cents >= 0),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    robot_cents INTEGER NOT NULL DEFAULT 0 CHECK (robot_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'maintenance', 'closed')),
    created_at TEXT NOT NULL,
    CHECK (capacity = 4 * tables),
    CHECK (kind = 'indoor'
        OR (air_conditioned = 0 AND floor != 'sprung-wood'))
);
CREATE INDEX table_tennis_halls_kind_status
    ON table_tennis_halls (kind, status, code);
CREATE TABLE table_tennis_bookings (
    id INTEGER PRIMARY KEY,
    hall_id INTEGER NOT NULL REFERENCES table_tennis_halls(id),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL CHECK (ends_at > starts_at),
    guests INTEGER NOT NULL CHECK (guests > 0),
    tables_used INTEGER NOT NULL DEFAULT 1
        CHECK (tables_used BETWEEN 1 AND 12),
    format TEXT NOT NULL DEFAULT 'singles'
        CHECK (format IN ('singles', 'doubles')),
    purpose TEXT NOT NULL DEFAULT 'match'
        CHECK (purpose IN ('match', 'practice', 'coaching', 'tournament')),
    scoring TEXT NOT NULL DEFAULT 'games-11'
        CHECK (scoring IN ('games-11', 'games-21')),
    best_of INTEGER NOT NULL DEFAULT 5 CHECK (best_of IN (3, 5, 7)),
    level TEXT NOT NULL DEFAULT 'all-levels'
        CHECK (level IN ('beginner', 'intermediate', 'advanced', 'all-levels')),
    coach TEXT NOT NULL DEFAULT '',
    umpire TEXT NOT NULL DEFAULT '',
    youngest_age INTEGER NOT NULL DEFAULT 0
        CHECK (youngest_age BETWEEN 0 AND 120),
    ball_type TEXT NOT NULL DEFAULT 'plastic'
        CHECK (ball_type IN ('plastic', 'celluloid')),
    wind_knots INTEGER NOT NULL DEFAULT 0
        CHECK (wind_knots BETWEEN 0 AND 12),
    bats_used INTEGER NOT NULL DEFAULT 0
        CHECK (bats_used >= 0 AND bats_used <= guests),
    balls_used INTEGER NOT NULL DEFAULT 1
        CHECK (balls_used BETWEEN 1 AND 72 AND balls_used >= tables_used),
    shoes_used INTEGER NOT NULL DEFAULT 0
        CHECK (shoes_used >= 0 AND shoes_used <= guests),
    robots_used INTEGER NOT NULL DEFAULT 0
        CHECK (robots_used >= 0 AND robots_used <= tables_used),
    bat_cents INTEGER NOT NULL DEFAULT 0 CHECK (bat_cents >= 0),
    ball_cents INTEGER NOT NULL DEFAULT 0 CHECK (ball_cents >= 0),
    shoe_cents INTEGER NOT NULL DEFAULT 0 CHECK (shoe_cents >= 0),
    robot_cents INTEGER NOT NULL DEFAULT 0 CHECK (robot_cents >= 0),
    hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0),
    deposit_cents INTEGER NOT NULL CHECK (deposit_cents >= 0),
    deposit_status TEXT NOT NULL DEFAULT 'held'
        CHECK (deposit_status IN ('held', 'returned', 'forfeited')),
    status TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked', 'cancelled', 'completed')),
    invoiced_invoice_id INTEGER REFERENCES invoices(id),
    created_at TEXT NOT NULL,
    CHECK ((format = 'singles' AND guests = 2 * tables_used)
        OR (format = 'doubles' AND guests = 4 * tables_used)),
    CHECK (purpose != 'coaching' OR coach != ''),
    CHECK (level != 'advanced' OR coach != ''),
    CHECK (purpose != 'tournament'
        OR (umpire != '' AND ball_type = 'plastic'
            AND best_of IN (5, 7) AND tables_used >= 2)),
    CHECK (robots_used = 0 OR purpose IN ('practice', 'coaching')),
    CHECK (youngest_age = 0 OR youngest_age >= 6)
);
CREATE INDEX table_tennis_bookings_hall_window
    ON table_tennis_bookings (hall_id, status, starts_at, ends_at);
CREATE INDEX table_tennis_bookings_customer
    ON table_tennis_bookings (customer_id, status);
        """,
    ),
)
