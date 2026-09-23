"""Closed allowlists for the generic writers in ``store``.

Table and column names are interpolated into SQL by those writers,
so they are restricted to these sets rather than trusted from
callers. Split out of ``store`` to keep that module focused on
persistence mechanics.
"""

from __future__ import annotations

UNIQUE_TABLES = frozenset(
    "fuel_tanks lockers moorings pedestals seasonal_rates stack_slots venues picnic_areas "
    "gym_rooms gym_equipment clubhouse_rooms observatory_decks sauna_rooms pool_lanes "
    "courts bowling_lanes arcade_rooms library_rooms yoga_studios coworking_zones "
    "karaoke_rooms recording_studios pilates_studios escape_rooms hot_tubs dance_studios "
    "photo_studios massage_rooms climbing_walls squash_courts spinning_studios "
    "martial_arts_studios boxing_rings rowing_studios fencing_halls archery_ranges "
    "badminton_courts basketball_courts golf_bays table_tennis_halls volleyball_courts "
    "dodgeball_courts pickleball_courts handball_courts futsal_courts lacrosse_fields "
    "softball_diamonds rugby_pitches field_hockey_pitches baseball_diamonds "
    "gaelic_football_pitches cricket_grounds netball_courts australian_football_ovals "
    "hurling_pitches korfball_courts shinty_pitches bandy_rinks tchoukball_courts "
    "floorball_rinks rink_hockey_rinks ice_hockey_rinks broomball_rinks "
    "roller_hockey_rinks ringette_rinks curling_sheets ice_stock_lanes "
    "sledge_hockey_rinks speed_skating_ovals ice_dance_rinks "
    "synchronized_skating_rinks short_track_rinks figure_skating_rinks "
    "bobsleigh_tracks luge_tracks skeleton_tracks ski_jumping_hills "
    "catering_items "
    "winter_spaces "
    "trailer_bays bait_freezer_lockers kennel_runs battery_lockers "
    "yard_spaces access_keys membership_tiers waste_containers tender_spots parking_zones "
    "staff".split()
)

STATUS_TABLES = frozenset(
    "access_passes event_bookings locker_rentals lockers mooring_stays moorings "
    "credit_notes documents pedestal_assignments pedestals regatta_entries regattas "
    "service_bookings stack_bookings stack_slots venues picnic_areas picnic_bookings "
    "gym_rooms gym_equipment gym_bookings clubhouse_rooms clubhouse_bookings "
    "observatory_decks observatory_bookings sauna_rooms sauna_bookings pool_lanes "
    "pool_bookings courts court_bookings bowling_lanes bowling_bookings arcade_rooms "
    "arcade_bookings library_rooms library_bookings yoga_studios yoga_bookings "
    "coworking_zones coworking_bookings karaoke_rooms karaoke_bookings "
    "recording_studios recording_bookings "
    "pilates_studios pilates_bookings escape_rooms escape_bookings "
    "hot_tubs hot_tub_bookings dance_studios dance_bookings photo_studios photo_bookings "
    "massage_rooms massage_bookings climbing_walls climbing_bookings "
    "squash_courts squash_bookings "
    "spinning_studios spinning_bookings martial_arts_studios martial_arts_bookings "
    "boxing_rings boxing_bookings rowing_studios rowing_bookings fencing_halls fencing_bookings "
    "archery_ranges archery_bookings badminton_courts badminton_bookings "
    "basketball_courts basketball_bookings golf_bays golf_bookings "
    "table_tennis_halls table_tennis_bookings volleyball_courts volleyball_bookings "
    "dodgeball_courts dodgeball_bookings pickleball_courts pickleball_bookings "
    "handball_courts handball_bookings futsal_courts futsal_bookings "
    "lacrosse_fields lacrosse_bookings softball_diamonds softball_bookings baseball_diamonds "
    "baseball_bookings "
    "rugby_pitches rugby_bookings field_hockey_pitches field_hockey_bookings "
    "gaelic_football_pitches gaelic_football_bookings cricket_grounds cricket_bookings "
    "netball_courts netball_bookings australian_football_ovals australian_football_bookings "
    "hurling_pitches hurling_bookings korfball_courts korfball_bookings shinty_pitches "
    "shinty_bookings bandy_rinks bandy_bookings tchoukball_courts "
    "tchoukball_bookings floorball_rinks floorball_bookings rink_hockey_rinks "
    "rink_hockey_bookings ice_hockey_rinks ice_hockey_bookings broomball_rinks "
    "broomball_bookings roller_hockey_rinks roller_hockey_bookings "
    "ringette_rinks ringette_bookings curling_sheets curling_bookings "
    "ice_stock_lanes ice_stock_bookings sledge_hockey_rinks "
    "sledge_hockey_bookings speed_skating_ovals synchronized_skating_rinks "
    "speed_skating_bookings synchronized_skating_bookings ice_dance_rinks "
    "ice_dance_bookings short_track_rinks short_track_bookings "
    "figure_skating_rinks figure_skating_bookings bobsleigh_tracks "
    "bobsleigh_bookings luge_tracks luge_bookings skeleton_tracks "
    "skeleton_bookings ski_jumping_hills ski_jumping_bookings "
    "catering_items "
    "winter_bookings winter_spaces trailer_bays trailer_bookings bait_freezer_lockers "
    "bait_freezer_rentals kennel_runs kennel_bookings battery_lockers battery_sessions "
    "yard_spaces access_keys "
    "bank_lines charter_boats "
    "charter_bookings incidents key_issues listings memberships offers plan_visits "
    "storm_events sublets waste_containers tender_spots tender_assignments visitors "
    "parking_zones parking_permits claims comms quotes surveys inspections staff shifts".split()
)

INVOICED_TABLES = frozenset(
    "event_bookings picnic_bookings gym_bookings clubhouse_bookings observatory_bookings "
    "sauna_bookings pool_bookings court_bookings bowling_bookings arcade_bookings "
    "library_bookings yoga_bookings coworking_bookings karaoke_bookings "
    "recording_bookings pilates_bookings escape_bookings hot_tub_bookings dance_bookings "
    "photo_bookings massage_bookings climbing_bookings squash_bookings spinning_bookings "
    "martial_arts_bookings boxing_bookings rowing_bookings fencing_bookings archery_bookings "
    "badminton_bookings basketball_bookings golf_bookings table_tennis_bookings "
    "volleyball_bookings dodgeball_bookings pickleball_bookings handball_bookings "
    "futsal_bookings lacrosse_bookings softball_bookings rugby_bookings field_hockey_bookings "
    "baseball_bookings "
    "gaelic_football_bookings cricket_bookings netball_bookings australian_football_bookings "
    "hurling_bookings korfball_bookings shinty_bookings bandy_bookings "
    "tchoukball_bookings floorball_bookings rink_hockey_bookings ice_hockey_bookings "
    "broomball_bookings roller_hockey_bookings ringette_bookings curling_bookings "
    "ice_stock_bookings sledge_hockey_bookings speed_skating_bookings "
    "synchronized_skating_bookings "
    "ice_dance_bookings short_track_bookings figure_skating_bookings "
    "bobsleigh_bookings luge_bookings skeleton_bookings ski_jumping_bookings "
    "fuel_sales haul_outs "
    "pedestal_assignments regatta_entries service_bookings charter_bookings "
    "parking_permits kennel_bookings battery_sessions".split()
)

RECORD_TABLES = frozenset(
    "access_keys assets bait_batches bait_items bait_sales battery_lockers "
    "battery_sessions bikes boat_shows buoy_defects buoy_inspections buoy_work "
    "buoys catering_items cinema_bookings cinema_rooms cinema_screenings "
    "cleaning_jobs cleaning_plans comms courtesy_bookings courtesy_cars cranes "
    "dredging_logs dredging_projects dues_rates expenses ferry_routes fuel_prices "
    "fuel_tanks gift_cards helipads inspection_items inspections kennel_bookings "
    "kennel_care_logs kennel_runs listings loyalty_accounts loyalty_events "
    "machines membership_tiers outboard_motors parking_permits patrol_checks "
    "patrol_routes patrols plan_visits plans pressure_units products ramp_lanes "
    "regattas sales service_bookings solar_arrays staff sublets surveys taxi_boats "
    "tide_events tours trailer_bays trailer_bookings valeting_packages venues "
    "visitors waste_containers water_samples weather_readings wifi_plans "
    "wifi_vouchers yard_spaces bait_freezer_rentals courtesy_bookings "
    "fishing_permits gym_bookings key_issues parasail_slots ramp_permits ramp_slots "
    "shuttle_runs taxi_bookings taxi_trips waste_collections".split()
)

COUNT_COLUMNS = frozenset(
    "channel connector direction format fuel_type kind permit_type species status tier".split()
)

SUM_COLUMNS = frozenset(
    "actual_cents actual_wh capacity capacity_watts charge_cents commission_cents "
    "deposit_cents estimated_cents estimated_wh fare_cents fee_cents litres "
    "panel_count people price_cents sale_cents seats session_cents total_cents".split()
)

SUM_INVOICE_COLUMNS = frozenset("invoice_id invoiced_invoice_id".split())
