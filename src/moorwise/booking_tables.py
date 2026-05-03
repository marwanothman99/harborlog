"""Closed allowlists for the generic writers in ``booking_common``.

Table and column names are interpolated into SQL by those writers,
so they are restricted to these sets rather than trusted from
callers, mirroring ``store_tables``.
"""

from __future__ import annotations

STATUS_ENTITIES = {
    "shuttle_runs": "shuttle_run",
    "shuttle_bookings": "shuttle_booking",
    "ferry_trips": "ferry_trip",
    "ferry_tickets": "ferry_ticket",
    "tour_departures": "tour_departure",
    "tour_tickets": "tour_ticket",
    "parasail_slots": "parasail_slot",
    "parasail_bookings": "parasail_booking",
    "taxi_trips": "taxi_trip",
    "taxi_bookings": "taxi_booking",
}

BOOKING_PARENTS = {
    "shuttle_bookings": "run_id",
    "ferry_tickets": "trip_id",
    "tour_tickets": "departure_id",
    "parasail_bookings": "slot_id",
    "taxi_bookings": "trip_id",
}

COUNT_TABLES = frozenset(
    "shuttle_runs shuttle_bookings ferry_trips ferry_tickets tour_departures tour_tickets "
    "parasail_slots parasail_bookings charter_bookings event_bookings picnic_bookings "
    "gym_bookings clubhouse_bookings observatory_bookings sauna_bookings pool_bookings "
    "taxi_trips taxi_bookings court_bookings bowling_bookings arcade_bookings "
    "library_bookings yoga_bookings coworking_bookings karaoke_bookings recording_bookings "
    "pilates_bookings escape_bookings hot_tub_bookings dance_bookings photo_bookings "
    "massage_bookings climbing_bookings squash_bookings spinning_bookings "
    "martial_arts_bookings boxing_bookings rowing_bookings fencing_bookings "
    "archery_bookings badminton_bookings basketball_bookings golf_bookings table_tennis_bookings "
    "volleyball_bookings dodgeball_bookings pickleball_bookings handball_bookings "
    "futsal_bookings lacrosse_bookings softball_bookings rugby_bookings "
    "field_hockey_bookings baseball_bookings gaelic_football_bookings cricket_bookings "
    "netball_bookings australian_football_bookings hurling_bookings korfball_bookings "
    "shinty_bookings bandy_bookings floorball_bookings tchoukball_bookings "
    "rink_hockey_bookings ice_hockey_bookings broomball_bookings "
    "roller_hockey_bookings ringette_bookings curling_bookings ice_stock_bookings "
    "sledge_hockey_bookings speed_skating_bookings "
    "synchronized_skating_bookings ice_dance_bookings short_track_bookings "
    "figure_skating_bookings bobsleigh_bookings luge_bookings "
    "skeleton_bookings ski_jumping_bookings".split()
)

PRICE_COLUMNS = {
    ("ferry_routes", "fare_cents"): "ferry_route",
    ("tours", "price_cents"): "tour",
    ("parasail_slots", "price_cents"): "parasail_slot",
}

UNIQUE_CODE_TABLES = frozenset("ferry_routes tours".split())

WINDOW_TABLES = {
    ("charter_bookings", "boat_id"),
    ("event_bookings", "venue_id"),
    ("picnic_bookings", "area_id"),
    ("gym_bookings", "room_id"),
    ("clubhouse_bookings", "room_id"),
    ("observatory_bookings", "deck_id"),
    ("sauna_bookings", "room_id"),
    ("pool_bookings", "lane_id"),
    ("court_bookings", "court_id"),
    ("bowling_bookings", "lane_id"),
    ("arcade_bookings", "room_id"),
    ("library_bookings", "room_id"),
    ("yoga_bookings", "studio_id"),
    ("coworking_bookings", "zone_id"),
    ("karaoke_bookings", "room_id"),
    ("recording_bookings", "studio_id"),
    ("hot_tub_bookings", "tub_id"),
    ("pilates_bookings", "studio_id"),
    ("escape_bookings", "room_id"),
    ("dance_bookings", "studio_id"),
    ("photo_bookings", "studio_id"),
    ("massage_bookings", "room_id"),
    ("spinning_bookings", "studio_id"),
    ("martial_arts_bookings", "studio_id"),
    ("climbing_bookings", "wall_id"),
    ("squash_bookings", "court_id"),
    ("boxing_bookings", "ring_id"),
    ("rowing_bookings", "studio_id"),
    ("fencing_bookings", "hall_id"),
    ("archery_bookings", "range_id"),
    ("badminton_bookings", "court_id"),
    ("basketball_bookings", "court_id"),
    ("golf_bookings", "bay_id"),
    ("table_tennis_bookings", "hall_id"),
    ("volleyball_bookings", "court_id"),
    ("dodgeball_bookings", "court_id"),
    ("pickleball_bookings", "court_id"),
    ("handball_bookings", "court_id"),
    ("futsal_bookings", "court_id"),
    ("lacrosse_bookings", "field_id"),
    ("field_hockey_bookings", "pitch_id"),
    ("rugby_bookings", "pitch_id"),
    ("softball_bookings", "diamond_id"),
    ("baseball_bookings", "diamond_id"),
    ("gaelic_football_bookings", "pitch_id"),
    ("cricket_bookings", "ground_id"),
    ("netball_bookings", "court_id"),
    ("australian_football_bookings", "oval_id"),
    ("hurling_bookings", "pitch_id"),
    ("korfball_bookings", "court_id"),
    ("shinty_bookings", "pitch_id"),
    ("bandy_bookings", "rink_id"),
    ("tchoukball_bookings", "court_id"),
    ("floorball_bookings", "rink_id"),
    ("rink_hockey_bookings", "rink_id"),
    ("ice_hockey_bookings", "rink_id"),
    ("roller_hockey_bookings", "rink_id"),
    ("broomball_bookings", "rink_id"),
    ("ringette_bookings", "rink_id"),
    ("curling_bookings", "sheet_id"),
    ("ice_stock_bookings", "lane_id"),
    ("sledge_hockey_bookings", "rink_id"),
    ("speed_skating_bookings", "oval_id"),
    ("synchronized_skating_bookings", "rink_id"),
    ("ice_dance_bookings", "rink_id"),
    ("short_track_bookings", "rink_id"),
    ("figure_skating_bookings", "rink_id"),
    ("bobsleigh_bookings", "track_id"),
    ("luge_bookings", "track_id"),
    ("skeleton_bookings", "track_id"),
    ("ski_jumping_bookings", "hill_id"),
}

REVENUE_TABLES = frozenset(
    "charter_bookings event_bookings picnic_bookings gym_bookings clubhouse_bookings "
    "observatory_bookings sauna_bookings pool_bookings court_bookings bowling_bookings "
    "arcade_bookings library_bookings yoga_bookings coworking_bookings karaoke_bookings "
    "recording_bookings hot_tub_bookings pilates_bookings escape_bookings dance_bookings "
    "photo_bookings massage_bookings climbing_bookings squash_bookings spinning_bookings "
    "martial_arts_bookings boxing_bookings rowing_bookings fencing_bookings archery_bookings "
    "badminton_bookings basketball_bookings golf_bookings table_tennis_bookings "
    "volleyball_bookings dodgeball_bookings pickleball_bookings handball_bookings "
    "futsal_bookings lacrosse_bookings softball_bookings rugby_bookings "
    "field_hockey_bookings baseball_bookings gaelic_football_bookings cricket_bookings "
    "netball_bookings australian_football_bookings hurling_bookings korfball_bookings "
    "shinty_bookings bandy_bookings floorball_bookings rink_hockey_bookings "
    "tchoukball_bookings ice_hockey_bookings broomball_bookings "
    "roller_hockey_bookings ringette_bookings curling_bookings ice_stock_bookings "
    "sledge_hockey_bookings speed_skating_bookings "
    "synchronized_skating_bookings ice_dance_bookings short_track_bookings "
    "figure_skating_bookings bobsleigh_bookings luge_bookings "
    "skeleton_bookings ski_jumping_bookings".split()
)
