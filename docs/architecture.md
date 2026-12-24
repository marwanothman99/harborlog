# Architecture

Moorwise is layered so each rule has one home. A command flows in one
direction only:

```
operator / script
      |
      v
cli.py + cli_*.py      parse flags, global options, exit-code mapping
      |
      v
handlers*.py           arguments -> one domain call -> payload (thin)
      |
      v
domain modules         rules, state machines, conflict checks, reports
      |                (registry, bookings, billing, fuel, engines, ...)
      v
store.py               SQLite connection, BEGIN IMMEDIATE transactions,
                       audit trail, migrations, health probe
      |
      v
one SQLite file        mode 0600, no network, no telemetry
```

Cross-cutting pieces sit beside that flow, not inside it: `render.py`
formats payloads as text or JSON and derives nothing; `pricing.py`,
`scheduling.py`, `reporting.py`, and `maintenance.py` are pure maths with
no database access; `validate.py` and `errors.py` give every module the
same input rules and typed errors with stable codes; `actors.py` decides
whether a caller may run a command at all (roles, strict mode, tokens)
before dispatch. Shared mechanics for the three big module families live
in `jobs_common.py`, `hire_common.py`, and `booking_common.py`, so a
fix to invoice-once, ceiling-hour billing, or seat-capacity checks lands
once instead of fifteen times.

## Invariants

- A berth-night is promised once. Reservations and active contracts share
  one occupancy check, executed inside `BEGIN IMMEDIATE` so concurrent
  operators cannot both pass the check and both insert.
- Invoice totals are derived from lines, never stored, so they cannot
  disagree with the lines. Status is recomputed from payments in the same
  transaction that records the payment.
- Every mutation writes an audit row in the same transaction, under a
  required non-blank actor. Entries are SHA-256 hash-chained to their
  predecessor (`audit verify` recomputes the chain); pre-chain rows
  stay NULL-hashed legacy entries rather than being retroactively
  stamped.
- Money is integer USD cents everywhere; fractional cents are refused,
  never rounded silently. Dates are ISO; stay intervals are half-open
  `[start, end)` unless a module documents an inclusive window.
- Nothing is silently clamped, defaulted, or skipped: overpayment,
  over-capacity, and out-of-state transitions are refused whole, and
  partial answers are reported as partial with exit code 1.
- Migrations are append-only and contiguity-checked; each applies
  atomically. Shipped migrations are never edited.
- Import applies the whole file in one transaction into an empty database;
  unknown tables or columns fail the import. Import files are size-bounded
  (64 MiB) and exports are written mode `0600`.
- Read-only commands open the database with SQLite `mode=ro`: they never
  create, migrate, or write. Database and OS errors leave through the same
  typed exit-code contract as validation errors, never as tracebacks.
- All SQL values are bound parameters. The only interpolated identifiers
  come from closed allowlists in `store.py`, the `*_common.py` modules,
  and `transfer.py`.

## Data and egress

All data lives in one SQLite file (mode `0600`). Moorwise makes no network
calls and sends nothing anywhere. Export is a JSON document the operator
chooses to write; backup is a verified copy of the database file, and
restore verifies before it replaces anything.

## Module layout

No source file exceeds 500 lines. The CLI parser is split by area
(`cli_core`, `cli_operations`, `cli_services`, `cli_facilities`,
`cli_jobs`, `cli_leisure`, `cli_admin`, shared `cli_common`); depth
handlers are split the same way (`handlers_marina`, `handlers_finance`,
`handlers_site`, `handlers_customer`, `handlers_harbour`,
`handlers_jobs`, `handlers_leisure`) behind the thin
`handlers_depth.dispatch_depth` router; migrations live in
`schema_migrations_1` … `schema_migrations_28`, concatenated in order
by `schema.py`. New migrations append to the last chunk.

## Module map

Every module in `src/harborlog`, grouped by area. Each module opens with a
docstring stating its invariants; that docstring is the contract.

### Entry and presentation

- `cli.py` — Command-line entry point: parse, call a handler, format, exit.
- `config.py` — Optional TOML config file for the global options.
- `cli_common.py` — Shared helpers for building the command-line parser; the venue shell (`venue_group`) declares the add leaf's code/name and hourly/deposit options once for every venue family (the gym declares no deposit), a venue family's own parser module takes the bound add/book leaves from `venue_leaves` (match-sport families from `sport_leaves`, which derives the labels from the command and unit, carries the shared booking tail, and declares the measured-rectangle add options for families that opt in) and declares only its own options on them, choice lists single-sourced from the domain module's constants.
- `cli_runtime.py` — CLI runtime support: structured logging, error log, config resolution.
- `cli_readonly.py` — Read-only command classification: which leaves open the database `mode=ro`.
- `cli_core.py` — Core marina operations: customers, vessels, berths, bookings, billing, crew.
- `cli_operations.py` — Site operations: events, storage, services, documents, and security.
- `cli_services.py` — Customer services: charters, memberships, visitors, and compliance.
- `cli_facilities.py` — Facilities and commerce: rentals, shop, laundry, budgets, and transport.
- `cli_jobs.py` — Workshop and harbour jobs: engines, rigging, trades, and salvage.
- `cli_leisure.py` — Leisure hire and activities: shuttle, bikes, kayaks, tours, and shows.
- `cli_admin.py` — Reports, data transfer, backup, and the audit trail.
- `handlers.py` — CLI handlers: parse-shaped arguments in, domain call, payload out.
- `handlers_operations.py` — CLI handlers for billing, operations, reports, and data transfer.
- `handlers_depth.py` — Thin dispatcher over the grouped depth command handlers; its command set is the union of the groups' route tables, each derived from its own table plus impure extras.
- `handlers_common.py` — Table-driven dispatch for the depth command handlers; `route(..., same="code customer_id:customer")` forwards namespace attributes, renamed where parser and domain spellings differ; `venue_routes` derives a venue family's create/book forwarding from the domain signatures and carries its cancel/complete and deposit leaves.
- `handlers_marina.py` — CLI handlers: Fuel dock, yard, crew, events, passes, tariffs, lockers, services and moorings.
- `handlers_finance.py` — CLI handlers: Credits, winter storage, regattas, deposits, dunning, dry stack, documents, credit.
- `handlers_site.py` — CLI handlers: Waste, keys, charters, sublets, storm preparation, memberships, bank.
- `handlers_customer.py` — CLI handlers: Parking, claims, communications, quotes, inspections, gift cards, loyalty,.
- `handlers_harbour.py` — CLI handlers: Fuel prices, tides, budgets, assets, dredging, water quality, carts, ferries,.
- `handlers_jobs.py` — CLI handlers: Pilotage, towage, harbour dues, salvage, trade jobs, shuttle, bike and kayak hire,.
- `handlers_leisure.py` — CLI handlers: Harbour tours, boat show, jet ski hire and parasailing.
- `handlers_leisure_venues.py` — Shared venue-family routes merged by the leisure dispatcher.
- `handlers_leisure_sports.py` — Match-sport venue routes (court, pitch, field and diamond families) merged by the leisure dispatcher.
- `render.py` — Text rendering for CLI results. Formatting only; no derivations.
- `completions.py` — Shell completion scripts generated from the argument parser.
- `manpage.py` — The harborlog(1) manual page generated from the argument parser.
- `doctor.py` — Deep read-only operational checks behind `doctor`.

### Core marina

- `registry.py` — Customers, vessels, and berths: the marina's standing records.
- `bookings.py` — Reservations, long-term contracts, and the waitlist.
- `contracts.py` — Long-term berth contracts, sharing the reservation occupancy rules.
- `waitlist.py` — Waitlist: vessels waiting for a berth that fits and is free.
- `billing.py` — Invoices, payments, and utility meter billing.
- `contract_billing.py` — Contract billing, late fees, and invoice splitting.
- `utility_billing.py` — Utility billing runs: turn meter readings into one invoice per berth.
- `statements.py` — Customer statements and insurance expiry alerts.
- `operations.py` — Maintenance work orders and marina-level reports.
- `maintenance.py` — Work-order queue planning: urgency, ordering, recurrence, SLAs.
- `csv_io.py` — CSV import and export for the standing records.
- `transfer.py` — Export, import, backup, and restore.
- `transfer_tables.py` — Tables carried by an export, in foreign-key-safe order.
- `encrypted_backup.py` — Passphrase-encrypted backup format (PBKDF2 + HMAC stream, encrypt-then-MAC).

### Money and customer accounts

- `credits.py` — Credit notes and payment allocation across a customer's invoices.
- `credit_limits.py` — Customer credit control: limits, holds, and exposure.
- `deposits.py` — Security deposits ledger.
- `dunning.py` — Dunning reminders for overdue invoices.
- `giftcards.py` — Gift cards: prepaid balances redeemed against invoices.
- `loyalty.py` — Loyalty points earned on paid invoices and redeemed for value.
- `memberships.py` — Club memberships: tiers, annual terms, guest passes, and discounts.
- `reconciliation.py` — Bank reconciliation: statement lines matched against recorded payments.
- `quotes.py` — Berth quotes: priced offers kept as history until they convert.
- `comms.py` — Customer communications log and contact preferences.
- `claims.py` — Insurance claims against vessel policies.
- `documents.py` — Customer and vessel documents with expiry tracking.
- `brokerage.py` — Boat brokerage: sale listings, buyer offers, and commission invoicing.

### Site and facilities

- `fuel.py` — Fuel dock: tanks, supplier deliveries, and sales to vessels.
- `fuelprices.py` — Fuel price history: what diesel and petrol cost, from when.
- `yard.py` — Haul-out and boatyard: yard spaces, lifts, launches, and storage billing.
- `crew.py` — Marina staff and shifts: rostering rules and payroll arithmetic.
- `events.py` — Clubhouse and venue event bookings.
- `passes.py` — Guest and vehicle access passes for the marina gate.
- `tariffs.py` — Seasonal berth tariffs: date-ranged multipliers on the nightly rate.
- `lockers.py` — Storage lockers, dinghy racks, and trailer bays rented by the month.
- `services.py` — Marina services: pump-out, laundry, battery charging, crane lifts.
- `moorings.py` — Swing moorings: inspection-gated stays in the mooring field.
- `winter.py` — Winter storage: indoor sheds and outdoor hardstanding by the month.
- `trailers.py` — Boat trailer storage: bays priced by axles and length.
- `baitfreezers.py` — Bait freezer lockers: monthly rentals, deposits, temperature excursions.
- `kennels.py` — Pet boarding kennels: species/weight-rated runs, nightly stays, care logs.
- `kennel_reports.py` — Kennel overdue stays and occupancy/revenue report.
- `battery_lockers.py` — Battery charging lockers: connector/power-rated compartments, pricing, quotes.
- `battery_sessions.py` — Charging sessions: booking gates, lifecycle, deposits, metered invoicing.
- `battery_locker_reports.py` — Charge readings with safety alerts, overdue sessions, report.
- `drystack.py` — Dry-stack storage: racked slots by level, billed by the month.
- `pedestals.py` — Shore-power pedestals: rated supply points assigned to vessels by the day.
- `tenders.py` — Tender dock spots rented by the month to a customer's small boats.
- `parking.py` — Car parking zones and the permits that fill them, day by day.
- `carts.py` — Dock carts: the hand carts customers borrow to move gear along the dock.
- `laundry.py` — Laundry room: washers, dryers, and per-cycle billing.
- `chandlery.py` — Chandlery shop: stocked products, basket sales, and refunds.
- `icebait.py` — Ice and bait items and dated batches with expiry sweep.
- `icebait_sales.py` — Ice and bait FIFO sales, refunds, invoicing, and reports.
- `rentals.py` — Equipment rentals: bookable kit, deposits, and day-rate billing.
- `wifi.py` — WiFi vouchers: prepaid marina internet access by days and data.
- `keys.py` — Access key and fob management.
- `waste.py` — Environmental waste log: containers, deposits, and collections.

### Harbour operations

- `ferries.py` — Harbour ferry: routes, scheduled trips, and seat tickets.
- `shuttle.py` — Marina shuttle: scheduled runs and passenger seat bookings.
- `watertaxi.py` — Marina water taxi: boats, pier-to-pier trips and seat bookings.
- `tides.py` — Tide tables: high and low water events, ranges, and the next tide.
- `weather.py` — Harbour weather log: observations, daily summaries, and gale days.
- `dredging.py` — Dredging projects: planned volumes, daily logs, and budget variance.
- `waterquality.py` — Harbour water quality samples and compliance reporting.
- `buoys.py` — Navigation buoys: inspections and defects.
- `buoy_work.py` — Buoy servicing work, overdue checks, and reports.
- `storm.py` — Storm preparation: forecast events and per-vessel readiness actions.
- `incidents.py` — Security and safety incidents around the marina.
- `patrols.py` — Dock patrols: routes, checkpoint checks, and completion reporting.
- `inspections.py` — Safety inspections and their corrective actions.
- `surveys.py` — Vessel condition surveys and their findings.
- `visitors.py` — Visiting vessels: guest berthing for boats that are not customers yet.
- `sublets.py` — Slip subletting: a contract holder lets their berth to another customer.
- `charters.py` — Charter fleet bookings.
- `regattas.py` — Regattas: race entries, results, and entry-fee invoicing.
- `service_plans.py` — Recurring maintenance service plans for vessels.
- `cleaning.py` — Recurring and one-off boat cleaning.
- `budgets.py` — Operating budgets and the expenses measured against them.
- `assets.py` — Marina fixed assets and straight-line depreciation.

### Workshop and vessel jobs

- `engines.py` — Engine service: scheduled work, completion, invoicing, service dues.
- `outboard_motors.py` — Outboard motor registry: serial-numbered motors owned by customers.
- `outboards.py` — Outboard bench jobs: custody lifecycle, component pricing, invoicing.
- `outboard_reports.py` — Outboard service dues and reporting.
- `rigging.py` — Rigging work: standing and running rigging, tuning, inspection.
- `electronics.py` — Marine electronics: installs, repairs, and calibrations.
- `valeting.py` — Boat valeting: wash, polish, and detailing packages booked per vessel.
- `pressure.py` — Pressure washing: rated units, surface-safe jobs, detergent billing.
- `pressure_units.py` — Pressure washing unit registry and pricing.
- `pressure_reports.py` — Pressure washing overdue list and reporting.
- `solar.py` — Solar panel cleaning: customer arrays, method-priced jobs, output gain.
- `solar_arrays.py` — Solar array registry and pricing.
- `solar_reports.py` — Solar cleaning overdue list and reporting.
- `handlers_solar.py` — Solar cleaning handler routes.
- `diving.py` — Diving services: hull cleans, propeller work, anodes, inspections.
- `sailrepair.py` — Sail loft repair jobs.
- `transport.py` — Boat transport: moving a vessel between places by road or water.
- `pilotage.py` — Pilotage: harbour pilots guiding vessels between locations.
- `towage.py` — Towage: moving a vessel under tow behind a named tug.
- `cranes.py` — Harbour crane lifts: rated cranes, timed lift slots, vessel weight checks.
- `helipads.py` — Marina helipads: rated pads, timed slots, aircraft weight and landing weather gates.
- `helipad_queries.py` — Helipad reads: pad and booking queries, weather check, report.
- `harbourdues.py` — Harbour dues: tonnage-based charges for time spent in the harbour.
- `salvage.py` — Salvage cases: recovering a vessel and charging the salvage award.
- `antifouling.py` — Antifouling: hull paint jobs, completion, invoicing, paint usage.
- `carpentry.py` — Carpentry jobs: joinery and woodwork billed as labour plus materials.
- `plumbing.py` — Marine plumbing: freshwater, wastewater, bilge, and seacock work.
- `upholstery.py` — Upholstery workshop jobs: cushions, covers, and cabin trim.

### Leisure hire and activities

- `bikehire.py` — Bike hire: the marina's rental bikes, hired out by the hour.
- `kayaks.py` — Kayak hire: the small fleet customers take out by the hour.
- `paddleboards.py` — Paddleboard hire: the boards customers take out by the hour.
- `dinghies.py` — Dinghy hire: a small fleet let by the day.
- `jetski.py` — Jet ski hire: powered craft let out by the hour, fuel included.
- `tours.py` — Harbour tours: guided trips, scheduled departures, and seat tickets.
- `parasailing.py` — Parasailing: timed flight slots and passenger seat bookings.
- `ramp.py` — Boat ramp launch permits: lanes, timed slots and vehicle permits.
- `picnic.py` — Barbecue and picnic areas: capacity-checked bookings with held deposits.
- `gym.py` — Gym and fitness rooms: shared-capacity bookings, equipment reservations, members-only gate.
- `clubhouse.py` — Clubhouse room hire: capacity-checked bookings with held deposits.
- `sauna.py` — Sauna and steam rooms: kind-checked operating temperatures, exclusive bookings with held deposits.
- `pool.py` — Swimming pool lanes: dimension-checked lanes, exclusive bookings with held deposits.
- `courts.py` — Tennis and padel courts: kind-checked surfaces, player-count and floodlight gates, equipment hire, exclusive bookings with held deposits.
- `bowling.py` — Bowling lanes: tenpin/duckpin lanes, player/game/shoe/bumper gates, exclusive bookings with held deposits.
- `arcade.py` — Arcade and game rooms: kind/machine/minimum-age gates, token packs, exclusive bookings with held deposits.
- `karaoke.py` — Karaoke rooms: kind/microphone/screen gates, soundproof curfew, refreshment packs, exclusive bookings with held deposits.
- `hottubs.py` — Hot tubs: kind/jet-seat/volume/temperature/cover gates, youngest-age and requested-temperature gates, towel hire lines, exclusive bookings with held deposits.
- `escape.py` — Escape rooms: kind/difficulty/puzzle gates, fixed session length, party/age/experience gates, hint/photo/live-actor lines, exclusive bookings with held deposits.
- `recording.py` — Recording studios: kind/channel/mix/booth gates, purpose rules, engineer and finished-track lines, exclusive bookings with held deposits.
- `library.py` — Library reading rooms: kind/desk/outlet/collection gates, purpose and printing lines, exclusive bookings with held deposits.
- `yoga.py` — Yoga studios: kind/heated-temperature/mat/prop gates, style and level, mat hire lines, exclusive bookings with held deposits.
- `pilates.py` — Pilates studios: kind/apparatus gates, focus and level, reformer hire lines, exclusive bookings with held deposits.
- `dance.py` — Dance studios: kind/floor/barre gates, style and level, shoe hire lines, exclusive bookings with held deposits.
- `photo.py` — Photo studios: kind/backdrop/strobe/changing-room gates, purpose rules, photographer and retouched-image lines, exclusive bookings with held deposits.
- `cli_photo.py` — Photo studio parser leaves (split out at the jobs/leisure line cap).
- `massage.py` — Massage rooms: kind/table/shower gates, treatment and pressure rules, aromatherapy pack lines, exclusive bookings with held deposits.
- `cli_wellness.py` — Wellness parser leaves (massage rooms; split out at the jobs/leisure line cap).
- `spinning.py` — Spinning studios: kind/screen/fan gates, style and level, bike/monitor/shoe hire lines, exclusive bookings with held deposits.
- `cli_spinning.py` — Spinning studio parser leaves (split out at the jobs/leisure line cap).
- `climbing.py` — Climbing walls: kind/height/auto-belay gates, discipline and level, harness and shoe hire lines, exclusive bookings with held deposits.
- `cli_climbing.py` — Climbing wall parser leaves (split out at the jobs/leisure line cap).
- `squash.py` — Squash courts: kind/width and glass-wall gates, format and purpose, junior eyewear, racket, ball and eyewear hire lines, exclusive bookings with held deposits.
- `cli_squash.py` — Squash court parser leaves (split out at the jobs/leisure line cap).
- `martial_arts.py` — Martial arts studios: kind/mat-area/bag gates, discipline and level, sparring protection rules, glove and shin-guard hire lines, exclusive bookings with held deposits.
- `cli_martial_arts.py` — Martial arts studio parser leaves (split out at the jobs/leisure line cap).
- `boxing.py` — Boxing rings: kind/canvas/rope gates, format and level, contact protection rules, glove and headgear hire lines, exclusive bookings with held deposits.
- `cli_boxing.py` — Boxing ring parser leaves (split out at the jobs/leisure line cap).
- `rowing.py` — Rowing erg studios: kind/air-erg/water-erg gates, format, target rate and split rules, slider/monitor/seat-pad hire lines, exclusive bookings with held deposits.
- `cli_rowing.py` — Rowing erg studio parser leaves (split out at the jobs/leisure line cap).
- `fencing.py` — Fencing halls: kind/piste/electric gates, weapon and format rules, mask/jacket/weapon hire lines, exclusive bookings with held deposits.
- `cli_fencing.py` — Fencing hall parser leaves (split out at the jobs/leisure line cap).
- `archery.py` — Archery ranges: kind/distance/floodlight gates, discipline, purpose and level, supervision and arm-guard rules, bow/arm-guard/target-face hire lines, exclusive bookings with held deposits.
- `cli_archery.py` — Archery range parser leaves (split out at the jobs/leisure line cap).
- `badminton.py` — Badminton courts: kind/ceiling/surface gates, format, purpose and scoring, feather-shuttle and wind rules, racket/shuttle/shoe hire lines, exclusive bookings with held deposits.
- `cli_badminton.py` — Badminton court parser leaves (split out at the jobs/leisure line cap).
- `basketball.py` — Basketball courts: kind/size/surface/ceiling/floodlight gates, format, purpose and level, scoreboard and shot-clock rules, ball-size and junior rules, ball/bib/shoe hire lines, exclusive bookings with held deposits.
- `cli_basketball.py` — Basketball court parser leaves (split out at the jobs/leisure line cap).
- `volleyball.py` — Volleyball courts: kind/surface/ceiling/floodlight gates, division net heights, format, purpose and scoring, beach and wind rules, ball/knee-pad/shoe hire lines, exclusive bookings with held deposits.
- `cli_volleyball.py` — Volleyball court parser leaves (split out at the jobs/leisure line cap).
- `dodgeball.py` — Dodgeball courts: kind/surface/ceiling/floodlight gates, format, purpose and ball type, junior foam-ball and wind rules, ball/knee-pad/bib/shoe hire lines, exclusive bookings with held deposits.
- `cli_dodgeball.py` — Dodgeball court parser leaves (split out at the jobs/leisure line cap).
- `pickleball.py` — Pickleball courts: kind/surface/ceiling/floodlight gates, format, purpose and scoring, ball-type and wind rules, paddle/ball/shoe hire lines, exclusive bookings with held deposits.
- `cli_pickleball.py` — Pickleball court parser leaves (split out at the jobs/leisure line cap).
- `handball.py` — Handball courts: kind/size/surface/ceiling/floodlight gates, format, purpose and defense, scoreboard, suspension-clock and resin rules, ball-size and junior rules, ball/bib/shoe/goalkeeper-glove hire lines, exclusive bookings with held deposits.
- `cli_handball.py` — Handball court parser leaves (split out at the jobs/leisure line cap).
- `futsal.py` — Futsal courts: kind/size/surface/ceiling/floodlight gates, format, purpose, division and level, referee, foul-board, halves and accumulated-foul rules, ball-size and junior rules, ball/bib/shoe/goalkeeper-glove hire lines, exclusive bookings with held deposits.
- `cli_futsal.py` — Futsal court parser leaves (split out at the jobs/leisure line cap).
- `lacrosse.py` — Lacrosse fields: kind/shape/surface/ceiling/floodlight/board gates, format, purpose, division and contact, scoreboard and shot-clock rules, quarter and junior rules, ball/stick/helmet/glove/goalie-set hire lines, exclusive bookings with held deposits.
- `cli_lacrosse.py` — Lacrosse field parser leaves (split out at the jobs/leisure line cap).
- `softball.py` — Softball diamonds: kind/capacity/base/fence gates, format, purpose, division and level, umpire and scorekeeper, backstop/dugout/scoreboard, innings and ball-size rules, bat/glove/helmet/ball hire lines, exclusive bookings with held deposits.
- `cli_softball.py` — Softball diamond parser leaves (split out at the jobs/leisure line cap).
- `rugby.py` — Rugby pitches: kind/surface/dimension/post gates, format, purpose, division and level, referee and touch-judge, scrum and lineout, scoreboard and padded-post rules, ball-size and junior rules, ball/bib/headguard/mouthguard/boot hire lines, exclusive bookings with held deposits.
- `cli_rugby.py` — Rugby pitch parser leaves (split out at the jobs/leisure line cap).
- `field_hockey.py` — Field hockey pitches: kind/size/surface/ceiling/floodlight/watering gates, format, purpose, division and level, umpire and second-umpire, scoreboard and video-umpire, quarter and junior rules, ball/stick/shin-guard/bib/goalkeeper-kit hire lines, exclusive bookings with held deposits.
- `cli_field_hockey.py` — Field hockey pitch parser leaves (split out at the jobs/leisure line cap).
- `baseball.py` — Baseball diamonds: kind/capacity/base/mound/fence gates, format, purpose, division and level, umpire and base umpire, backstop/dugout/bullpen/scoreboard, innings, bat-material, designated-hitter, mercy-rule and pitch-limit rules, bat/glove/helmet/catcher-kit/ball/pitching-machine hire lines, exclusive bookings with held deposits.
- `cli_baseball.py` — Baseball diamond parser leaves (split out at the jobs/leisure line cap).
- `gaelic_football.py` — Gaelic football pitches: kind/surface/dimension/goal gates, format, purpose, division and level, referee and linesman, advanced-mark and sin-bin, scoreboard and goal-net rules, ball-size and junior rules, ball/bib/glove/mouthguard/boot hire lines, exclusive bookings with held deposits.
- `cli_gaelic_football.py` — Gaelic football pitch parser leaves (split out at the jobs/leisure line cap).
- `cricket.py` — Cricket grounds: kind/capacity/boundary/pitch-length gates, format, purpose, division and level, umpires and scorer, sightscreen/scoreboard/nets rules, overs and innings, ball-type and junior rules, bat/pad/glove/helmet/stump/ball hire lines, exclusive bookings with held deposits.
- `cli_cricket.py` — Cricket ground parser leaves (split out at the jobs/leisure line cap).
- `netball.py` — Netball courts: kind/size/surface/ceiling/floodlight gates, ring-height, format, purpose, division and level, umpire and second-umpire, scoreboard and post-padding, quarter and ball-size rules, ball/bib/shoe hire lines, exclusive bookings with held deposits.
- `cli_netball.py` — Netball court parser leaves (split out at the jobs/leisure line cap).
- `australian_football.py` — Australian football ovals: kind/surface/dimension/post-set gates, format, purpose, division and level, field/boundary/goal umpires, contact, restart, send-off and mercy-rule, scoreboard, padded-post and siren rules, ball-size and junior rules, ball/bib/mouthguard/boot/headgear hire lines, exclusive bookings with held deposits.
- `cli_australian_football.py` — Australian football oval parser leaves (split out at the jobs/leisure line cap).
- `shinty.py` — Shinty pitches: kind/surface/dimension/ceiling/floodlight/board gates, format, purpose, division and level, referee and goal judge, scoreboard and goal-net, half and junior helmet rules, ball/caman/helmet/bib/boot/goalkeeper-kit hire lines, exclusive bookings with held deposits.
- `cli_shinty.py` — Shinty pitch parser leaves (split out at the jobs/leisure line cap).
- `hurling.py` — Hurling pitches: kind/surface/dimension/goal gates, format, purpose, division (camogie) and level, referee, linesman and umpire, sin-bin and penalty-competition, scoreboard, goal-net and dugout rules, sliotar-type and junior rules, sliotar/hurley/helmet/bib/boot hire lines, exclusive bookings with held deposits.
- `cli_hurling.py` — Hurling pitch parser leaves (split out at the jobs/leisure line cap).
- `korfball.py` — Korfball courts: kind/size/surface/ceiling/floodlight gates, korf-height, format, purpose, division (mixed/junior/masters) and level, referee and second-referee, scoreboard, shot-clock and post-padding, half and ball-size rules, beach barefoot gate, ball/bib/shoe hire lines, exclusive bookings with held deposits.
- `cli_korfball.py` — Korfball court parser leaves (split out at the jobs/leisure line cap).
- `floorball.py` — Floorball rinks: kind/surface/dimension/ceiling/board-height gates, format, purpose, division and level, referee and second-referee, scoreboard and penalty-bench, period, extra-time, shootout, ball-type and junior eyewear rules, goalkeeper-no-stick gate, ball/stick/bib/goalkeeper-kit/eyewear hire lines, exclusive bookings with held deposits.
- `cli_floorball.py` — Floorball rink parser leaves (split out at the jobs/leisure line cap).
- `tchoukball.py` — Tchoukball courts: kind/size/surface/ceiling/floodlight gates, rebound-frame and forbidden-zone, format, purpose, division (mixed/junior/masters) and level, referee and second-referee, scoreboard and landing-mat, period, pass-limit and ball-size rules, beach barefoot gate, ball/bib/knee-pad/shoe hire lines, exclusive bookings with held deposits.
- `cli_tchoukball.py` — Tchoukball court parser leaves (split out at the jobs/leisure line cap).
- `rink_hockey.py` — Rink hockey rinks: kind/size/surface/ceiling/floodlight/board gates, format, purpose, division and level, referee and second-referee, scoreboard and penalty-box, half, shootout and junior helmet rules, ball/stick/skate/helmet/glove/goalkeeper-kit hire lines, exclusive bookings with held deposits.
- `cli_rink_hockey.py` — Rink hockey rink parser leaves (split out at the jobs/leisure line cap).
- `roller_hockey.py` — Roller hockey rinks: kind/size/surface/ceiling/floodlight/board gates, format, purpose, division and level, referee and linesman, scoreboard and penalty-box, period, body-checking, shootout and junior helmet rules, puck/stick/skate/helmet/glove/shin-guard/goalkeeper-kit hire lines, exclusive bookings with held deposits.
- `cli_roller_hockey.py` — Roller hockey rink parser leaves.
- `broomball.py` — Broomball rinks: kind/size/surface/ceiling/floodlight/board gates, format, purpose, division and level, referee and second-referee, scoreboard, goal-net and penalty-box, half, extra-time, shootout, resurfaced-ice, wind and daylight rules, broom/shoe/helmet gates, ball/broom/shoe/helmet/bib/goalkeeper-kit hire lines, exclusive bookings with held deposits.
- `cli_broomball.py` — Broomball rink parser leaves.
- `ringette.py` — Ringette rinks: kind/size/surface/ceiling/floodlight/board gates, format, purpose, division and level, referee and second-referee, scoreboard, shot-clock, goal-net, free-play-line, resurfacer and penalty-box rules, half, extra-time, shootout, sin-bin, resurfaced-ice, wind and daylight rules, stick/skate/helmet gates, ring/stick/skate/helmet/glove/bib/goalkeeper-kit hire lines, exclusive bookings with held deposits.
- `cli_ringette.py` — Ringette rink parser leaves.
- `curling.py` — Curling sheets: kind/size/surface/ceiling/floodlight/hack gates, format, purpose, division and level, referee and umpire, scoreboard and pebbler, end, extra-end, draw-shot, prepared-ice, wind and daylight rules, stone/broom/shoe/slider/gripper/stabilizer/helmet hire lines, exclusive bookings with held deposits.
- `cli_curling.py` — Curling sheet parser leaves.
- `sledge_hockey.py` — Sledge hockey rinks: kind/size/surface/dimension/ceiling/floodlight/board/glass gates, format, purpose, division and level, referee and linesman, scoreboard, goal-net, accessible-bench, accessible-changing-room and resurfacer rules, period, overtime, shootout and junior helmet rules, puck/sledge/stick-pair/helmet/glove/pad/goalkeeper-kit hire lines, exclusive bookings with held deposits.
- `cli_sledge_hockey.py` — Sledge hockey rink parser leaves.
- `ice_stock.py` — Ice stock lanes: kind/size/surface/ceiling/floodlight/board/resurfacer gates, format, purpose, division and level, referee and second-referee, scoreboard, target-marking and prepared-lane rules, end, extra-time, tiebreak-end, throwing-distance, wind and daylight rules, stock/shoe gates, stock/shoe/glove/bib/measuring-kit hire lines, exclusive bookings with held deposits.
- `cli_ice_stock.py` — Ice stock lane parser leaves.
- `speed_skating.py` — Speed skating ovals: kind/size/surface/ceiling/floodlight/lane gates, format, purpose, division and level, referee, timekeeper and starter, timing, photo-finish, safety-padding and resurfacer rules, distance, heat, lane, resurfaced-ice, wind and daylight rules, skate/helmet/glove/suit/timing-chip hire lines, exclusive bookings with held deposits.
- `cli_speed_skating.py` — Speed skating oval parser leaves.
- `short_track.py` — Short track rinks: kind/size/surface/ceiling/floodlight/track gates, format, purpose, division and level, referee, starter and timekeeper, timing, photo-finish, safety-mat and resurfacer rules, distance, heat, resurfaced-ice, wind and daylight rules, skate/helmet/glove/suit/neck-guard/timing-chip hire lines, exclusive bookings with held deposits.
- `cli_short_track.py` — Short track rink parser leaves.
- `synchronized_skating.py` — Synchronized skating rinks: kind/size/surface/ceiling/floodlight gates, format, purpose, division and level, referee, technical controller and music operator, music, judges'-stand, boards and resurfacer rules, element, lift, program, run, resurfaced-ice, wind and daylight rules, skate/costume/glove hire lines, exclusive bookings with held deposits.
- `cli_synchronized_skating.py` — Synchronized skating rink parser leaves.
- `ice_dance.py` — Ice dance rinks: kind/size/surface/ceiling/floodlight/boards gates, format, purpose, division and level, referee, technical specialist and technical controller, sound-system, judges'-stand, kiss-and-cry and resurfacer rules, program, performance, lift, music, resurfaced-ice, wind and daylight rules, skate/costume/glove/helmet hire lines, exclusive bookings with held deposits.
- `cli_ice_dance.py` — Ice dance rink parser leaves.
- `figure_skating.py` — Figure skating rinks: kind/size/surface/ceiling/floodlight/boards gates, format, purpose, division and level, referee, judge and technical specialist, music-system, judging-stand, scoreboard and resurfacer rules, segment, routine, program, music, resurfaced-ice, wind and daylight rules, skate/helmet/glove/costume hire lines, exclusive bookings with held deposits.
- `cli_figure_skating.py` — Figure skating rink parser leaves.
- `bobsleigh.py` — Bobsleigh tracks: refrigeration/size/length/curve/drop/start-house/floodlight gates, crew format, purpose, division and level, referee, starter and jury president, braking-straight, timing and scoreboard rules, run, start-position, prepared-ice, wind and daylight rules, sled/helmet/glove/suit/spike-shoe hire lines, exclusive bookings with held deposits.
- `cli_bobsleigh.py` — Bobsleigh track parser leaves.
- `luge.py` — Luge tracks: refrigeration/size/length/curve/drop/start-ramp/floodlight gates, format, purpose, division and level, referee, starter and technical delegate, start-handle, finish-outrun, timing and scoreboard rules, run, start-position, prepared-ice, wind and daylight rules, sled/helmet/glove/suit/boot hire lines, exclusive bookings with held deposits.
- `cli_luge.py` — Luge track parser leaves.
- `skeleton.py` — Skeleton tracks: refrigeration/size/length/curve/drop/start-house/floodlight gates, format, purpose, division and level, referee, starter and jury president, start-groove, braking-straight, timing and scoreboard rules, run, start-position, prepared-ice, wind and daylight rules, sled/helmet/glove/suit/shoe hire lines, exclusive bookings with held deposits.
- `cli_skeleton.py` — Skeleton track parser leaves.
- `ski_jumping.py` — Ski jumping hills: landing-surface/size/hill-size/K-point/inrun/outrun/floodlight gates, format, purpose, division and level, referee, judge and technical delegate, judge-tower, wind-measurement, scoreboard, chairlift, snowmaking and inrun-refrigeration rules, round, start-gate, wind-compensation, prepared-inrun, wind and daylight rules, ski/helmet/suit/glove/boot hire lines, exclusive bookings with held deposits.
- `cli_ski_jumping.py` — Ski jumping hill parser leaves.
- `bandy.py` — Bandy rinks: kind/surface/dimension/ceiling/floodlight/board gates, format, purpose, division and level, referee and linesman, scoreboard, goal-net, resurfacer and penalty-box rules, half, sin-bin, penalty-stroke and junior helmet rules, goalkeeper-no-stick gate, ball/stick/helmet/bib/skate/goalkeeper-kit hire lines, exclusive bookings with held deposits.
- `cli_bandy.py` — Bandy rink parser leaves (split out at the jobs/leisure line cap).
- `ice_hockey.py` — Ice hockey rinks: kind/size/surface/dimension/ceiling/floodlight/board/glass gates, format, purpose, division and level, referee and linesman, scoreboard, goal-net, resurfacer and penalty-box rules, period, overtime, shootout, body-checking and junior helmet rules, puck/stick/helmet/glove/skate/pad/goalkeeper-kit hire lines, exclusive bookings with held deposits.
- `cli_ice_hockey.py` — Ice hockey rink parser leaves (split out at the jobs/leisure line cap).
- `golf.py` — Indoor golf simulator bays: kind/screen/monitor gates, format, purpose, holes, tee and slope rules, handedness club-set gates, club/shoe/ball-pack hire lines, exclusive bookings with held deposits.
- `cli_golf.py` — Golf simulator bay parser leaves (split out at the jobs/leisure line cap).
- `table_tennis.py` — Table tennis halls: kind/floor/table gates, format, purpose and scoring, tournament umpire and plastic-ball rules, ball-robot practice rule, bat/ball/shoe/robot hire lines, exclusive bookings with held deposits.
- `cli_table_tennis.py` — Table tennis hall parser leaves (split out at the jobs/leisure line cap).
- `coworking.py` — Coworking desk zones: kind/desk/monitor/booth/locker gates, purpose rules and hire lines, exclusive bookings with held deposits.
- `cinema.py` — Marina cinema: screening rooms, film screenings and seat bookings with an accessible-seat subset.
- `cinema_reports.py` — Cinema invoicing and occupancy/revenue reporting.
- `observatory.py` — Observatory deck hire: exclusive bookings, telescope reservations, optional guide, held deposits.
- `catering.py` — Catering catalog and add-on lines for clubhouse bookings.
- `fishing.py` — Fishing permits and catch logs for the marina's fishing water.
- `boatshow.py` — Boat shows and exhibitor stands.

### Shared mechanics

- `jobs_common.py` — Shared mechanics for the vessel job modules.
- `job_bookings.py` — Scheduled-job mechanics bound to one family's table and select.
- `hire_common.py` — Shared mechanics for the hire fleets (bikes, kayaks, boards, ...).
- `hire_bookings.py` — Hire-fleet mechanics bound to one family's spec and select.
- `hire_spec.py` — Hire fleet declarations: statuses, allowlists, and `FleetSpec`.
- `hire_reports.py` — Hire fleet report figures: counts, utilisation, and revenue.
- `booking_common.py` — Shared mechanics for seat and window bookings.
- `booking_tables.py` — Closed allowlists for the generic writers in `booking_common`.
- `venue_common.py` — Shared mechanics for bookable venues (picnic, clubhouse, gym, observatory, sauna, pool, courts, bowling, arcade, library, yoga, coworking, karaoke, pilates, recording, escape, hot tub, dance, photo, massage, climbing, squash, spinning, martial arts, boxing, rowing, fencing, archery, badminton, basketball, volleyball, table tennis, golf, dodgeball, pickleball, futsal, handball, softball, lacrosse, rugby, field hockey, gaelic football, cricket, baseball, netball, australian football, hurling, korfball, floorball, tchoukball, rink hockey, bandy, broomball, ringette, ice stock, sledge hockey, curling, speed skating, short track).
- `venue_bookings.py` — Venue mechanics bound to one family's spec through `bind_venue`; priced quantity extras declared by item stem through `hire` (explicit `priced_lines` where a column breaks the stem convention) are snapshotted onto the booking row at insert and invoiced from there. A family's create/book leaf forwards its own locals through `create_from`/`book_from`, declaring only its family columns as one `fields` string (`column:local` where the cleaned spelling differs) instead of a page of `field=field` lines, and a family declares its report head figures (groupings by bound choice column, flagged counts and sums) once in the `bind_venue` call and re-exports the bound `report` under its own report name instead of restating the spec in a wrapper.
- `venue_spec.py` — Venue declarations: the naming-convention spec factory, priced quantity lines and their hire-stem derivation, and the bound method shapes families re-export.
- `venue_guards.py` — Booking gates shared by the venue families (inventory, held equipment, room, instructor, whole-number ranges, boolean flags, indoor ceilings, floodlights, declared wind and unlit daylight closes with family-derived codes), re-exported by `venue_common.py`, plus the `BoundGuards` mixin carrying them bound to one family's spec for `VenueBookings`.
- `venue_sport_guards.py` — The bound `SportGuards` mixin carrying the match-sport gates (coaching and advanced coaches, match officials checked together in one `require_officials` call, beginner tournaments, format player counts, youngest and junior supervision (the usual age sequence in one `require_age` call), venue fittings and competitive windows) plus the plural flag, inventory, range and name checks, inherited by `VenueBookings`.
- `venue_match_guards.py` — The bound `MatchGuards` mixin (split from `venue_sport_guards` at its line cap) carrying the match-shape gates the court, pitch and rink families refuse alike: masters divisions, the match opening and officials from locals, venue shell and age divisions, format goals, both goalkeepers kitted, per-player competitive equipment, junior helmets, match balls, resurfaced ice, the competitive window, natural/synthetic ice surfaces and declared music, inherited by `VenueBookings`.
- `venue_segment_guards.py` — The bound `SegmentGuards` mixin (split from `venue_match_guards` at its line cap) carrying competitive segment counts and segment minutes, tournament extra time and shootouts, inherited through `MatchGuards`.
- `venue_tables.py` — Closed venue-table allowlist for the bound venue facade, plus the report column set assembled from `venue_columns`.
- `venue_columns.py` — Closed extra booking column allowlist for the bound venue facade (split out of `venue_tables` at its line cap).
- `venue_extra_columns.py` — Closed extra venue column allowlist (split out of `venue_columns` at its line cap).
- `venue_reports.py` — Aggregate figures for venue family reports, plus the bound `VenueReports` mixin carrying the declared-head report (the family's `ReportSpec` bound at `bind_venue`: flagged counts and sums as space-separated column strings, `key:column` where the report key renames the column; explicit report arguments override it) and its aggregate accessors for `VenueBookings`.
- `seat_bookings.py` — Seat-departure transitions and booking lists bound to one crossing family.
- `window_common.py` — Shared mechanics for timed window bookings and coded fleets.
- `pricing.py` — Money and pricing arithmetic.
- `scheduling.py` — Berth scheduling: half-open reservation intervals and physical fit.
- `reporting.py` — Pure invoice reporting aggregations.
- `validate.py` — Input validation shared by every domain module.
- `errors.py` — Typed errors with stable codes and a documented exit-status contract.
- `actors.py` — Actor registry, roles, and strict-mode authorization.

### Persistence

- `store.py` — SQLite persistence: migrations, transactions, and the audit trail, plus the generic record/count/sum readers (`fetch_record`, `counts_by`, `sum_column`, `deposit_sums`) over the closed allowlists in `store_tables.py`, with `sum_column` taking structured, bound-value conditions (status, invoice link, room window) rather than caller-supplied SQL fragments; re-exports the query helpers from `store_queries.py`.
- `store_queries.py` — Generic query and row helpers (`fetch_one`, `fetch_all`, `list_filtered`, …), split out of `store`.
- `store_tables.py` — Closed allowlists for the generic writers in `store`.
- `audit_chain.py` — SHA-256 hash-chain mechanics and verification for the audit trail.
- `schema.py` — Database schema: append-only migrations.
- `schema_migrations_1.py` — Append-only migrations 1-17.
- `schema_migrations_2.py` — Append-only migrations 18-33.
- `schema_migrations_3.py` — Append-only migrations 34-49.
- `schema_migrations_4.py` — Append-only migrations 50-65.
- `schema_migrations_5.py` — Append-only migrations 66-79.
- `schema_migrations_6.py` — Append-only migrations 80-93.
- `schema_migrations_7.py` — Append-only migrations 94-100.
- `schema_migrations_8.py` — Append-only migrations 101-109.
- `schema_migrations_9.py` — Append-only migrations 110-117.
- `schema_migrations_10.py` — Append-only migrations 118-124.
- `schema_migrations_11.py` — Append-only migrations 125-129.
- `schema_migrations_12.py` — Append-only migrations 130-134.
- `schema_migrations_13.py` — Append-only migrations 135-137.
- `schema_migrations_14.py` — Append-only migrations 138-141.
- `schema_migrations_15.py` — Append-only migrations 142-144.
- `schema_migrations_16.py` — Append-only migrations 145-147.
- `schema_migrations_17.py` — Append-only migrations 148-150.
- `schema_migrations_18.py` — Append-only migrations 151-153.
- `schema_migrations_19.py` — Append-only migrations 154-156.
- `schema_migrations_20.py` — Append-only migrations 157-158.
- `schema_migrations_21.py` — Append-only migrations 159-160.
- `schema_migrations_22.py` — Append-only migrations 161.
- `schema_migrations_23.py` — Append-only migrations 162-163.
- `schema_migrations_24.py` — Append-only migrations 164–165.
- `schema_migrations_25.py` — Append-only migrations 166-167.
- `schema_migrations_26.py` — Append-only migrations 168-169.
- `schema_migrations_27.py` — Append-only migrations 170-171.
- `schema_migrations_28.py` — Append-only migrations 172 onwards.

`metrics.py` is the read-only operational snapshot (counts, balances, schema version), renderable as Prometheus text exposition gauges.
- `courtesy.py` / `courtesy_reports.py` — Marina courtesy cars: licence-checked bookings, fuel and odometer settlement.
