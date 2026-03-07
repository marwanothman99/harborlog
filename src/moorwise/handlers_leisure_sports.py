"""Match-sport venue routes for the leisure handlers.

The shared nine-leaf venue routes for the court, pitch, field
and diamond families, declared together following the
``handlers_leisure_venues`` pattern instead of one module per
family; the leisure dispatcher merges these routes and keeps
the transition/deposit tables.
"""

from __future__ import annotations

from moorwise import (
    archery,
    australian_football,
    badminton,
    bandy,
    baseball,
    basketball,
    cricket,
    dodgeball,
    fencing,
    field_hockey,
    floorball,
    futsal,
    gaelic_football,
    golf,
    handball,
    hurling,
    korfball,
    lacrosse,
    netball,
    pickleball,
    rink_hockey,
    rugby,
    shinty,
    softball,
    table_tennis,
    tchoukball,
    volleyball,
)
from moorwise.handlers_common import Route, venue_routes

ROUTES: dict[tuple[str, str], Route] = {
    **venue_routes(
        "fencing",
        fencing,
        "hall",
        create_same="code name kind capacity pistes floor electric scoring_boxes "
        "mask_sets jacket_sets weapon_sets hourly_cents deposit_cents "
        "mask_cents jacket_cents weapon_cents",
        book_same="fencers weapon format level coach youngest_age pistes_used "
        "scoring_boxes_used masks_used jackets_used weapons_used",
    ),
    **venue_routes(
        "archery",
        archery,
        "range",
        create_same="code name kind capacity lanes max_distance_m target_faces "
        "bow_sets arm_guard_sets floodlit hourly_cents deposit_cents "
        "bow_cents arm_guard_cents face_cents",
        book_same="archers discipline purpose level instructor distance_m lanes_used "
        "bows_used arm_guards_used faces_used youngest_age",
    ),
    **venue_routes(
        "badminton",
        badminton,
        "court",
        create_same="code name kind surface ceiling_cm spectator_seats air_conditioned "
        "racket_sets shoe_pairs shuttles_available hourly_cents deposit_cents "
        "racket_cents shuttle_cents shoe_cents",
        book_same="players format purpose scoring best_of coach shuttle_type wind_knots "
        "rackets_used shuttles_used shoes_used",
    ),
    **venue_routes(
        "basketball",
        basketball,
        "court",
        create_same="code name kind court_size surface capacity length_cm ceiling_cm "
        "hoops spectator_seats floodlit scoreboard shot_clock balls_available bib_sets "
        "shoe_pairs hourly_cents deposit_cents ball_cents bib_cents shoe_cents",
        book_same="players format purpose level coach referee youngest_age ball_size "
        "periods period_minutes hoops_used wind_knots balls_used bibs_used shoes_used",
    ),
    **venue_routes(
        "golf-sim",
        golf,
        "bay",
        create_same="code name kind capacity screen_width_cm launch_monitors spectator_seats "
        "auto_tee putting_green left_handed_sets right_handed_sets shoe_pairs "
        "ball_packs_available hourly_cents deposit_cents club_cents shoe_cents ball_pack_cents",
        book_same="golfers format purpose level coach holes tee slope_rating youngest_age "
        "left_handed_golfers left_club_sets_used right_club_sets_used shoes_used "
        "ball_packs_used auto_tee_used putting_green_used",
    ),
    **venue_routes(
        "table-tennis",
        table_tennis,
        "hall",
        create_same="code name kind floor tables spectator_seats air_conditioned "
        "bat_sets shoe_pairs balls_available robots hourly_cents deposit_cents "
        "bat_cents ball_cents shoe_cents robot_cents",
        book_same="players tables_used format purpose scoring best_of level coach umpire "
        "youngest_age ball_type wind_knots bats_used balls_used shoes_used robots_used",
    ),
    **venue_routes(
        "volleyball",
        volleyball,
        "court",
        create_same="code name kind surface net_height_cm ceiling_cm spectator_seats "
        "floodlit balls_available knee_pads shoe_pairs hourly_cents deposit_cents "
        "ball_cents knee_pad_cents shoe_cents",
        book_same="players format purpose scoring best_of division level coach "
        "youngest_age wind_knots balls_used knee_pads_used shoes_used",
    ),
    **venue_routes(
        "dodgeball",
        dodgeball,
        "court",
        create_same="code name kind surface ceiling_cm spectator_seats "
        "floodlit balls_available knee_pads bib_sets shoe_pairs hourly_cents deposit_cents "
        "ball_cents knee_pad_cents bib_cents shoe_cents",
        book_same="players format purpose ball_type best_of level coach referee "
        "youngest_age wind_knots balls_used knee_pads_used bibs_used shoes_used",
    ),
    **venue_routes(
        "pickleball",
        pickleball,
        "court",
        create_same="code name kind surface ceiling_cm spectator_seats floodlit net_type "
        "paddle_sets shoe_pairs balls_available hourly_cents deposit_cents "
        "paddle_cents ball_cents shoe_cents",
        book_same="players format purpose scoring best_of level coach referee youngest_age "
        "ball_type wind_knots paddles_used balls_used shoes_used",
    ),
    **venue_routes(
        "handball",
        handball,
        "court",
        create_same="code name kind court_size surface capacity length_cm ceiling_cm "
        "goals spectator_seats floodlit scoreboard suspension_clock resin_allowed "
        "balls_available bib_sets shoe_pairs glove_pairs hourly_cents deposit_cents "
        "ball_cents bib_cents shoe_cents glove_cents",
        book_same="players format purpose level coach referee timekeeper youngest_age "
        "ball_size periods period_minutes goals_used defense resin_used wind_knots "
        "balls_used bibs_used shoes_used gloves_used",
    ),
    **venue_routes(
        "futsal",
        futsal,
        "court",
        create_same="code name kind court_size surface capacity length_cm width_cm "
        "ceiling_cm goals spectator_seats floodlit scoreboard foul_board balls_available "
        "bib_sets shoe_pairs glove_pairs hourly_cents deposit_cents ball_cents bib_cents "
        "shoe_cents glove_cents",
        book_same="players format purpose division level coach referee second_referee "
        "youngest_age ball_size halves half_minutes goals_used foul_limit "
        "extra_time_minutes wind_knots balls_used bibs_used shoes_used gloves_used",
    ),
    **venue_routes(
        "lacrosse",
        lacrosse,
        "field",
        create_same="code name kind surface capacity length_cm width_cm ceiling_cm goals "
        "spectator_seats floodlit scoreboard shot_clock boards balls_available stick_sets "
        "helmet_sets glove_pairs goalie_sets hourly_cents deposit_cents ball_cents "
        "stick_cents helmet_cents glove_cents goalie_cents",
        book_same="players format purpose division contact level coach referee youngest_age "
        "periods period_minutes goals_used wind_knots balls_used sticks_used helmets_used "
        "gloves_used goalie_sets_used",
    ),
    **venue_routes(
        "field-hockey",
        field_hockey,
        "pitch",
        plural="pitches",
        create_same="code name kind pitch_size surface capacity length_cm width_cm "
        "ceiling_cm goals spectator_seats floodlit scoreboard video_umpire "
        "watering_system dugouts balls_available stick_sets shin_guard_sets bib_sets "
        "keeper_kits hourly_cents deposit_cents ball_cents stick_cents "
        "shin_guard_cents bib_cents keeper_kit_cents",
        book_same="players format purpose division level coach umpire second_umpire "
        "youngest_age quarters quarter_minutes goals_used extra_time_minutes "
        "pitch_watered wind_knots balls_used sticks_used shin_guards_used bibs_used "
        "keeper_kits_used",
    ),
    **venue_routes(
        "rugby",
        rugby,
        "pitch",
        plural="pitches",
        create_same="code name kind surface capacity length_cm width_cm posts "
        "changing_rooms spectator_seats floodlit scoreboard padded_posts "
        "balls_available bib_sets headguards mouthguards boot_pairs hourly_cents "
        "deposit_cents ball_cents bib_cents headguard_cents mouthguard_cents boot_cents",
        book_same="players format purpose division level coach referee touch_judge "
        "youngest_age ball_size halves half_minutes scrums lineouts_used posts_used "
        "wind_knots balls_used bibs_used headguards_used mouthguards_used boots_used",
    ),
    **venue_routes(
        "softball",
        softball,
        "diamond",
        create_same="code name kind capacity base_distance_m fence_distance_m surface "
        "spectator_seats floodlit scoreboard backstop dugouts bat_sets glove_pairs "
        "helmet_sets balls_available hourly_cents deposit_cents bat_cents glove_cents "
        "helmet_cents ball_cents",
        book_same="players format purpose division level coach umpire scorekeeper innings "
        "youngest_age ball_size wind_knots bats_used gloves_used helmets_used balls_used",
    ),
    **venue_routes(
        "cricket",
        cricket,
        "ground",
        create_same="code name kind capacity boundary_m pitch_length_cm surface ceiling_cm "
        "spectator_seats changing_rooms floodlit scoreboard pitch_covers sightscreens nets "
        "bat_sets pad_sets glove_pairs helmet_sets stump_sets balls_available hourly_cents "
        "deposit_cents bat_cents pad_cents glove_cents helmet_cents stump_cents ball_cents",
        book_same="players format purpose division level coach umpire second_umpire scorer "
        "overs innings youngest_age ball_type wind_knots nets_used bats_used pads_used "
        "gloves_used helmets_used stumps_used balls_used",
    ),
    **venue_routes(
        "baseball",
        baseball,
        "diamond",
        create_same="code name kind capacity base_distance_m mound_distance_m fence_distance_m "
        "surface spectator_seats floodlit scoreboard backstop dugouts bullpens batting_cages "
        "bat_sets glove_pairs helmet_sets catcher_kits pitching_machines balls_available "
        "hourly_cents deposit_cents bat_cents glove_cents helmet_cents catcher_cents "
        "ball_cents machine_cents",
        book_same="players format purpose division level coach umpire base_umpire innings "
        "youngest_age pitch_limit bat_material designated_hitter mercy_rule_runs wind_knots "
        "bats_used gloves_used helmets_used catcher_kits_used balls_used machines_used",
    ),
    **venue_routes(
        "gaelic-football",
        gaelic_football,
        "pitch",
        plural="pitches",
        create_same="code name kind surface capacity length_cm width_cm goals "
        "changing_rooms spectator_seats floodlit scoreboard goal_nets dugouts "
        "balls_available bib_sets glove_sets mouthguards boot_pairs hourly_cents "
        "deposit_cents ball_cents bib_cents glove_cents mouthguard_cents boot_cents",
        book_same="players format purpose division level coach referee linesman timekeeper "
        "youngest_age ball_size halves half_minutes extra_time_minutes advanced_mark sin_bin "
        "goals_used wind_knots balls_used bibs_used gloves_used mouthguards_used boots_used",
    ),
    **venue_routes(
        "netball",
        netball,
        "court",
        create_same="code name kind court_size surface capacity length_cm width_cm "
        "ceiling_cm goal_posts ring_height_cm spectator_seats floodlit scoreboard "
        "post_padding balls_available bib_sets shoe_pairs hourly_cents deposit_cents "
        "ball_cents bib_cents shoe_cents",
        book_same="players format purpose division level coach umpire second_umpire "
        "youngest_age ball_size quarters quarter_minutes extra_time_minutes goals_used "
        "wind_knots balls_used bibs_used shoes_used",
    ),
    **venue_routes(
        "australian-football",
        australian_football,
        "oval",
        create_same="code name kind surface capacity length_cm width_cm post_sets "
        "changing_rooms spectator_seats floodlit scoreboard padded_posts siren "
        "interchange_benches balls_available bib_sets mouthguards boot_pairs "
        "headgear_sets hourly_cents deposit_cents ball_cents bib_cents "
        "mouthguard_cents boot_cents headgear_cents",
        book_same="players format purpose division level coach field_umpire "
        "boundary_umpire goal_umpire timekeeper youngest_age contact restart "
        "ball_size quarters quarter_minutes extra_time_minutes send_off "
        "mercy_rule_points post_sets_used wind_knots balls_used bibs_used "
        "mouthguards_used boots_used headgear_used",
    ),
    **venue_routes(
        "hurling",
        hurling,
        "pitch",
        plural="pitches",
        create_same="code name kind surface capacity length_cm width_cm goals "
        "changing_rooms spectator_seats floodlit scoreboard goal_nets dugouts "
        "balls_available hurley_sets helmet_sets bib_sets boot_pairs hourly_cents "
        "deposit_cents ball_cents hurley_cents helmet_cents bib_cents boot_cents",
        book_same="players format purpose division level coach referee linesman umpire "
        "timekeeper youngest_age sliotar_type halves half_minutes extra_time_minutes "
        "sin_bin penalty_competition goals_used wind_knots balls_used hurleys_used "
        "helmets_used bibs_used boots_used",
    ),
    **venue_routes(
        "korfball",
        korfball,
        "court",
        create_same="code name kind court_size surface capacity length_cm width_cm "
        "ceiling_cm korfs korf_height_cm spectator_seats floodlit scoreboard "
        "shot_clock post_padding balls_available bib_sets shoe_pairs hourly_cents "
        "deposit_cents ball_cents bib_cents shoe_cents",
        book_same="players format purpose division level coach referee second_referee "
        "youngest_age ball_size halves half_minutes extra_time_minutes korfs_used "
        "shot_clock_seconds wind_knots balls_used bibs_used shoes_used",
    ),
    **venue_routes(
        "shinty",
        shinty,
        "pitch",
        plural="pitches",
        create_same="code name kind surface capacity length_cm width_cm "
        "ceiling_cm goals spectator_seats changing_rooms floodlit scoreboard "
        "goal_nets boards balls_available caman_sets helmet_sets bib_sets "
        "boot_pairs keeper_kits hourly_cents deposit_cents ball_cents "
        "caman_cents helmet_cents bib_cents boot_cents keeper_kit_cents",
        book_same="players format purpose division level coach referee "
        "goal_judge youngest_age halves half_minutes extra_time_minutes "
        "goals_used wind_knots balls_used camans_used helmets_used bibs_used "
        "boots_used keeper_kits_used",
    ),
    **venue_routes(
        "floorball",
        floorball,
        "rink",
        create_same="code name kind surface capacity length_cm width_cm "
        "ceiling_cm goals board_height_cm spectator_seats scoreboard "
        "penalty_benches balls_available stick_sets bib_sets keeper_kits "
        "eyewear_sets hourly_cents deposit_cents ball_cents stick_cents "
        "bib_cents keeper_kit_cents eyewear_cents",
        book_same="players format purpose division level coach referee "
        "second_referee youngest_age ball_type periods period_minutes "
        "extra_time_minutes penalty_shootout goals_used balls_used sticks_used "
        "bibs_used keeper_kits_used eyewear_used",
    ),
    **venue_routes(
        "tchoukball",
        tchoukball,
        "court",
        create_same="code name kind court_size surface capacity length_cm width_cm "
        "ceiling_cm rebound_frames forbidden_zone_cm spectator_seats floodlit "
        "scoreboard landing_mats balls_available bib_sets knee_pads shoe_pairs "
        "hourly_cents deposit_cents ball_cents bib_cents knee_pad_cents shoe_cents",
        book_same="players format purpose division level coach referee "
        "second_referee youngest_age ball_size periods period_minutes "
        "extra_time_minutes frames_used max_passes wind_knots balls_used "
        "bibs_used knee_pads_used shoes_used",
    ),
    **venue_routes(
        "bandy",
        bandy,
        "rink",
        create_same="code name kind surface capacity length_cm width_cm "
        "ceiling_cm goals spectator_seats changing_rooms penalty_boxes "
        "floodlit scoreboard goal_nets boards resurfacer balls_available "
        "stick_sets helmet_sets bib_sets skate_pairs keeper_kits hourly_cents "
        "deposit_cents ball_cents stick_cents helmet_cents bib_cents "
        "skate_cents keeper_kit_cents",
        book_same="players format purpose division level coach referee linesman "
        "youngest_age halves half_minutes extra_time_minutes penalty_strokes "
        "sin_bin ice_resurfaced goals_used wind_knots balls_used sticks_used "
        "helmets_used bibs_used skates_used keeper_kits_used",
    ),
    **venue_routes(
        "rink-hockey",
        rink_hockey,
        "rink",
        create_same="code name kind rink_size surface capacity length_cm width_cm "
        "ceiling_cm goals spectator_seats changing_rooms floodlit scoreboard "
        "goal_nets boards penalty_box balls_available stick_sets skate_pairs "
        "helmet_sets glove_sets keeper_kits hourly_cents deposit_cents "
        "ball_cents stick_cents skate_cents helmet_cents glove_cents "
        "keeper_kit_cents",
        book_same="players format purpose division level coach referee "
        "second_referee youngest_age halves half_minutes extra_time_minutes "
        "penalty_shootout goals_used wind_knots balls_used sticks_used "
        "skates_used helmets_used gloves_used keeper_kits_used",
    ),
}
