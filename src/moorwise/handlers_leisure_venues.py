"""Venue-family routes for the leisure handlers.

The shared nine-leaf venue routes (add/list/show/status/book/list/
show/invoice/report) for the families declared inline here, split
out of ``handlers_leisure`` at its line cap. Families with their own
``handlers_<family>`` module keep their routes there; the leisure
dispatcher merges both and keeps the transition/deposit tables.
"""

from __future__ import annotations

from moorwise import (
    arcade,
    bowling,
    boxing,
    climbing,
    clubhouse,
    courts,
    coworking,
    dance,
    escape,
    gym,
    hottubs,
    karaoke,
    library,
    martial_arts,
    massage,
    observatory,
    photo,
    picnic,
    pilates,
    pool,
    recording,
    rowing,
    sauna,
    spinning,
    squash,
    yoga,
)
from moorwise.handlers_common import Route, venue_routes

ROUTES: dict[tuple[str, str], Route] = {
    **venue_routes(
        "picnic",
        picnic,
        "area",
        create_same="code name capacity grills hourly_cents deposit_cents",
        book_same="guests",
    ),
    **venue_routes(
        "gym",
        gym,
        "room",
        create_same="code name capacity hourly_cents members_only",
        book_same="people equipment",
    ),
    **venue_routes(
        "clubhouse",
        clubhouse,
        "room",
        create_same="code name capacity hourly_cents deposit_cents",
        book_same="guests",
    ),
    **venue_routes(
        "observatory",
        observatory,
        "deck",
        create_same="code name capacity telescopes hourly_cents guide_hourly_cents deposit_cents",
        book_same="guests purpose telescopes guide",
    ),
    **venue_routes(
        "sauna",
        sauna,
        "room",
        create_same="code name kind temperature_c capacity hourly_cents deposit_cents",
        book_same="guests",
        list_same="status kind limit",
    ),
    **venue_routes(
        "pool",
        pool,
        "lane",
        create_same="code name length_m depth_cm temperature_c capacity hourly_cents deposit_cents",
        book_same="guests",
        list_same="status limit",
    ),
    **venue_routes(
        "court",
        courts,
        "court",
        create_same="code name kind surface floodlit hourly_cents deposit_cents "
        "racket_cents ball_cents",
        book_same="players rackets ball_tubes",
        list_same="status kind surface limit",
    ),
    **venue_routes(
        "bowling",
        bowling,
        "lane",
        create_same="code name kind pinsetter bumpers hourly_cents deposit_cents shoe_cents",
        book_same="players games shoes bumpers",
        list_same="status kind pinsetter limit",
    ),
    **venue_routes(
        "arcade",
        arcade,
        "room",
        create_same="code name kind capacity machines minimum_age hourly_cents deposit_cents "
        "token_pack_cents",
        book_same="players youngest_age token_packs",
        list_same="status kind limit",
    ),
    **venue_routes(
        "library",
        library,
        "room",
        create_same="code name kind capacity desks outlets collection_items hourly_cents "
        "deposit_cents printing_cents",
        book_same="readers desks_used purpose outlets_used reserved_items printing_pages",
        list_same="status kind limit",
    ),
    **venue_routes(
        "yoga",
        yoga,
        "studio",
        create_same="code name kind capacity mats props heated temperature_c hourly_cents "
        "deposit_cents mat_cents",
        book_same="participants style level instructor mats_used props_used",
        list_same="status kind limit",
    ),
    **venue_routes(
        "coworking",
        coworking,
        "zone",
        create_same="code name kind capacity desks monitors phone_booths lockers hourly_cents "
        "deposit_cents monitor_cents locker_cents",
        book_same="workers desks_used purpose monitors_used booths_used lockers_used",
        list_same="status kind limit",
    ),
    **venue_routes(
        "karaoke",
        karaoke,
        "room",
        create_same="code name kind capacity microphones screens songs soundproof "
        "hourly_cents deposit_cents refreshment_cents",
        book_same="singers microphones_used song_requests refreshment_packs",
        list_same="status kind limit",
    ),
    **venue_routes(
        "recording",
        recording,
        "studio",
        create_same="code name kind capacity input_channels headphone_mixes "
        "isolation_booths hourly_cents deposit_cents engineer_hourly_cents mix_cents",
        book_same="musicians purpose channels_used mixes_used booths_used engineer tracks",
        list_same="status kind limit",
    ),
    **venue_routes(
        "pilates",
        pilates,
        "studio",
        create_same="code name kind capacity reformers chairs barrels hourly_cents "
        "deposit_cents reformer_cents",
        book_same="participants focus level instructor reformers_used chairs_used " "barrels_used",
        list_same="status kind limit",
    ),
    **venue_routes(
        "spinning",
        spinning,
        "studio",
        create_same="code name kind capacity bikes screens fans heart_monitors shoe_pairs "
        "hourly_cents deposit_cents monitor_cents shoe_cents",
        book_same="riders style level instructor bikes_used monitors_used shoes_used",
        list_same="status kind limit",
    ),
    **venue_routes(
        "martial-arts",
        martial_arts,
        "studio",
        create_same="code name kind capacity mat_area_sqm heavy_bags glove_pairs "
        "shin_guard_sets allows_sparring hourly_cents deposit_cents glove_cents "
        "shin_guard_cents",
        book_same="students discipline level instructor youngest_age sparring bags_used "
        "gloves_used shin_guards_used",
        list_same="status kind limit",
    ),
    **venue_routes(
        "escape-room",
        escape,
        "room",
        create_same="code name kind capacity difficulty puzzles duration_minutes min_players "
        "minimum_age live_actor hourly_cents deposit_cents hint_cents photo_cents actor_cents",
        book_same="players youngest_age experience hints_bought photo_packs actor_requested",
        list_same="status kind limit",
    ),
    **venue_routes(
        "dance",
        dance,
        "studio",
        create_same="code name kind capacity floor barre_places mirrors hourly_cents "
        "deposit_cents shoe_cents",
        book_same="dancers style level instructor barre_used shoes_used",
        list_same="status kind limit",
    ),
    **venue_routes(
        "hot-tub",
        hottubs,
        "tub",
        create_same="code name kind capacity volume_litres hourly_cents deposit_cents "
        "jet_seats jets towel_cents max_temperature_c cover",
        book_same="guests youngest_age jets_used towels temperature_c",
        list_same="status kind limit",
    ),
    **venue_routes(
        "photo-studio",
        photo,
        "studio",
        create_same="code name kind capacity backdrops strobes changing_rooms hourly_cents "
        "deposit_cents photographer_hourly_cents retouch_cents",
        book_same="subjects purpose backdrops_used strobes_used changing_rooms_used "
        "photographer retouches",
        list_same="status kind limit",
    ),
    **venue_routes(
        "massage",
        massage,
        "room",
        create_same="code name kind capacity tables showers heated_tables aromatherapy "
        "temperature_c hourly_cents deposit_cents aromatherapy_cents",
        book_same="guests treatment pressure therapist tables_used showers_used "
        "aromatherapy_packs",
        list_same="status kind limit",
    ),
    **venue_routes(
        "squash",
        squash,
        "court",
        create_same="code name kind width_cm back_wall floor spectator_seats "
        "air_conditioned racket_sets eyewear_sets balls_available hourly_cents "
        "deposit_cents racket_cents ball_cents eyewear_cents",
        book_same="players format purpose scoring best_of coach youngest_age "
        "rackets_used balls_used eyewear_used",
        list_same="status kind limit",
    ),
    **venue_routes(
        "climbing",
        climbing,
        "wall",
        create_same="code name kind capacity height_cm routes auto_belays harness_sets "
        "shoe_pairs hourly_cents deposit_cents harness_cents shoe_cents",
        book_same="climbers discipline level instructor youngest_age routes_used "
        "auto_belays_used harnesses_used shoes_used",
        list_same="status kind limit",
    ),
    **venue_routes(
        "boxing",
        boxing,
        "ring",
        create_same="code name kind capacity size_cm ropes glove_pairs headgear_sets "
        "hourly_cents deposit_cents glove_cents headgear_cents",
        book_same="boxers format level coach youngest_age rounds gloves_used headgear_used",
        list_same="status kind limit",
    ),
    **venue_routes(
        "rowing",
        rowing,
        "studio",
        create_same="code name kind capacity air_ergs water_ergs sliders screens "
        "heart_monitors seat_pads hourly_cents deposit_cents monitor_cents seat_pad_cents",
        book_same="rowers format level coach youngest_age target_rate_spm "
        "target_split_seconds ergs_used sliders_used monitors_used seat_pads_used",
        list_same="status kind limit",
    ),
}
