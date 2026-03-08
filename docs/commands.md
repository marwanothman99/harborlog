# Command reference

Global options come before the command: `--db PATH` (or `$MOORWISE_DB`),
`--json`, `--actor NAME` (or `$MOORWISE_ACTOR`, default `local-owner`),
`--verbose`, and `--log-format text|json` (default `text`; `json` writes
one JSON object per log line to stderr with `level`, `event`, `command`,
`action`, and `outcome`). `--error-log PATH` (or `$MOORWISE_ERROR_LOG`)
appends one JSON line per failed command (timestamp, `code`, `message`,
`command`, `action`, `exit_status`; never argv or secrets, and the actor
token is scrubbed from the message) to a local file, created mode `0600`;
successful commands write nothing, and an unwritable log only warns.

`--version` prints the version and exits. `--actor-token TOKEN` (or
`$MOORWISE_ACTOR_TOKEN`) supplies the actor token strict mode requires
when the actor has one set.

`--config PATH` (or `$MOORWISE_CONFIG`, else
`~/.config/moorwise/config.toml` when present) loads global-option
defaults from a TOML file with keys `db`, `actor`, `json`,
`log_format`, and `error_log`. Precedence is flag, then environment
variable, then config file, then built-in default; `--no-json`
overrides config `json = true`. Unknown keys, wrong types, malformed
TOML, and a named-but-missing file are typed exit-2 errors. The actor
token is never read from the config file.

List commands return at most 500 rows by default. Every list command
accepts `--limit N` to lift or lower that cap (`report customers` and
`audit list` keep their smaller defaults of 5 and 100). A limit below
1 is refused as unusable input (exit 2), never treated as unlimited.

Exit codes: `0` answered, `1` negative/partial answer (not found, conflict,
wrong state), `2` unusable input or environment.

## Setup

- `init` — create or migrate the database.
- `doctor [--backup-dir DIR] [--max-backup-age-days N]` — deep
  read-only checks: full integrity, foreign keys, migration state,
  audit hash chain, expired/malformed actor tokens (counts only),
  strict mode's active-admin invariant, and database-file permissions.
  Exit `0` when no problem is found, `1` with the full report when one
  is, `2` if the database is missing or the age limit is not positive.
  Backup recency is only checked when `--backup-dir` names where
  backups live (newest file there, default limit 7 days); Moorwise
  keeps no backup registry, so without it the check honestly reports
  `not_checked` as a warning instead of claiming a pass. Warnings
  (legacy audit entries, unchecked backup/permissions) never change
  the exit status.
- `health` — read-only probe for healthchecks/monitors: database
  reachable, schema version vs expected, `quick_check` integrity.
  Exit `0` healthy, `1` unhealthy (uninitialised or schema behind),
  `2` database missing. Never creates or migrates the database.
- `metrics` — read-only operational snapshot: entity counts, schema
  version, database size, audit volume, open invoice position.
- `metrics` — read-only operational snapshot in one set-based query:
  counts per major entity (customers, vessels, berths, reservations,
  contracts, invoices, payments, work orders) with active/open subsets,
  open-invoice count and balance in cents, audit events, schema version
  vs expected, table count, and database size in bytes. Exit `0` on an
  initialised database, `2` if missing or uninitialised. Never creates
  or migrates the database.
- `completions` — print a shell completion script for bash, zsh, or
  fish, generated from the argument parser itself, so every command,
  action, flag, and choice is included and cannot drift from the CLI.
  Needs no database and works before `init`. With `--json` the script
  is returned as a `script` field instead of raw text. Install by
  redirecting the output to your shell's completion directory, as the
  header comment in each script describes.
- `man` — print the moorwise(1) manual page in roff, generated from
  the argument parser itself: every leaf command with its flags,
  choices, and positionals, plus global options, exit status,
  environment, and files. Needs no database and works before `init`.
  With `--json` the page is returned as a `page` field instead of raw
  text. The committed copy lives at `docs/man/moorwise.1`; install by
  redirecting the output into a manpath directory, and regenerate it
  after any parser change (a guard test enforces the match).

## Registry

- `customer add|list|show|status`
- `vessel add|list|show`
- `berth add|list|show|status|availability`

Dimensions are centimetres. A vessel fits a berth when length and beam plus
50 cm clearance fit, and draft fits exactly.

## Bookings

- `reservation book|list|show|check-in|check-out|cancel|no-show`
  Interval `[start, end)`; the quote applies length-of-stay discounts
  (5% at 7 nights, 10% at 14, 20% at 30) and a 20% deposit is recorded.
  Insurance must cover the stay.
- `contract create|list|show|activate|end|terminate|invoice`
  Draft contracts do not block a berth; activation re-checks occupancy.
  `contract invoice` bills one period, prorated by calendar month, with
  `--include-deposit` for the first bill.
- `waitlist join|matches|offer|place|withdraw`

## Billing

- `invoice create|list|show|issue|void|pay|late-fee|split`
  Lines are `--line 'description:quantity:unit_cents'`, repeatable;
  `--tax-basis-points` adds a tax line. Pay with `--amount-cents` or a
  money string such as `--amount 12.34`. Overpayment is refused, never
  clamped. `late-fee` invoices the fee accrued past the grace days;
  `split` divides a draft across customers by weight.
- `meter record` — electricity (38 cents/kWh) and water (210 cents/m3);
  readings that go backwards or repeat a date are refused.

## Operations

- `work create|queue|sla|recurring|show|start|block|reopen|done|cancel`
  Closing requires `--actual-cents`. `--recurrence-days` on create makes
  completed work reappear under `work recurring` when next due.
- `report occupancy|arrears|revenue|customers`

## Data

- `export [--out FILE]`, `import FILE` (empty database only),
  `backup [--encrypt] DESTINATION`, `restore SOURCE DESTINATION`
  (target must not exist; `--encrypt` and restoring an encrypted
  backup read the passphrase from `$MOORWISE_BACKUP_PASSPHRASE` only,
  never from the command line),
  `audit list [--entity NAME] [--limit N]`, `audit verify`
  (recomputes the audit hash chain; exit 1 naming the first broken
  entry, pre-chain legacy entries counted separately)

- `fuel tank-add|tank-list|status|deliver|sell|invoice-sale|report`
  Deliveries cannot exceed tank capacity; sales cannot exceed the level.
  A sale to a vessel can be invoiced once.
- `yard space-add|space-list|space-status|schedule|list|show|lift|launch|cancel|invoice|report`
  Haul-outs check fit and space overlap; invoicing bills exact days ashore.
- `crew staff-add|staff-list|staff-status|shift|shift-list|complete|cancel-shift|weekly|payroll`
  Shifts are at most 16 hours with 8 hours rest between them; payroll pays
  completed minutes exactly.
- `csv export-customers|export-berths|import-customers|import-berths`
  Import is row-by-row under savepoints; rejected rows are reported with
  line numbers and the command exits 1 when any row was rejected.
- `report statement|insurance`
  A customer's invoices, payments, and open/overdue balances; vessels whose
  insurance expires within the window.

- `event venue-add|venue-list|venue-status|book|list|show|cancel|complete|invoice|report`
  Venue bookings check capacity, duration, and overlap; invoicing bills
  per started hour, once.
- `pass issue|list|show|revoke|check|report`
  Guest and vehicle passes: at most 30 days, five active per customer,
  one active pass per plate.
- `tariff add|list|delete|quote`
  Seasonal rate ranges multiply the nightly rate per night; reservation
  quotes use them automatically.
- `meter bill --berth-id N --customer-id N --due DATE`
  Invoices all unbilled meter consumption for a berth; first readings
  (unknown consumption) are reported as skipped, never guessed.

- `locker add|list|status|rent|rentals|end|cancel|invoice|report`
  Lockers, dinghy racks, trailer bays; monthly invoicing of whole months.
- `service book|list|show|done|cancel|invoice|report`
  Pump-out, laundry, battery charging, crane lifts (daily crane capacity).
- `mooring add|list|inspect|status|book|stays|occupy|complete|cancel|report`
  Swing moorings with length/weight limits and yearly inspection rule.
- `credit issue|list|show|void|apply|allocate|report`
  Credit notes applied whole to invoices; payments allocated oldest-first
  with the unallocated remainder reported.

- `winter space-add|space-list|space-status|book|bookings|store|launch|cancel|invoice|report`
- `trailer bay-add|bays|show-bay|bay-status|quote|book|bookings|show|store|collect|cancel|invoice|report`
  Boat trailer storage priced by base, axles and started metres, billed
  by whole months with the price components as separate invoice lines.
- `bait-freezer add|list|show|status|rent|rentals|show-rental|end|cancel|return-deposit|forfeit-deposit|invoice|record-temp|readings|report`
  Bait freezer lockers rented by the month with a deposit, declared
  bait weight against capacity, and temperature readings flagged as
  excursions above the setpoint margin.
- `kennel add|list|show|status|book|bookings|show-booking|check-in|check-out|cancel|return-deposit|forfeit-deposit|invoice|record-care|care-logs|overdue|report`
  Pet boarding kennel runs by species and weight rating, nightly stays
  with booked walks, a vaccination expiry gate covering checkout,
  care logs while checked in, and held deposits.
- `battery-locker add|list|show|status|reprice|quote|book|sessions|show-session|start|complete|cancel|return-deposit|forfeit-deposit|invoice|record-reading|readings|overdue|report`
  Battery charging lockers by connector and charger rating, timed
  sessions that must fit the estimated charge, metered watt-hour
  invoicing, safety-alert readings, and held deposits.
- `regatta create|list|close|finish|cancel|enter|entries|withdraw|result|dnf|invoice|results|report`
- `deposit hold|list|show|return|forfeit|apply|report`
- `dunning candidates|run|list|report` — staged overdue reminders at 7/30/60 days.

- `stack slot-add|slot-list|slot-status|book|bookings|store|launch|cancel|invoice|move|moves|report`
- `document add|list|show|void|expiring|expired|compliance|report`
- `credit-limit set|show|hold|release|check|report`
- `pedestal add|list|status|assign|assignments|end|cancel|invoice|report`

- `brokerage list-vessel|listings|show|withdraw|offer|offers|accept|reject|withdraw-offer|sell|report`
- `plan create|list|pause|resume|cancel|generate|visits|due|complete|skip|invoice|report`
- `waste container-add|containers|status|deposit|deposits|collect|collections|remove|report`
- `key add|list|issue|issues|return|lost|retire|overdue|report`

- `charter boat-add|boats|boat-status|book|bookings|complete|cancel|invoice|report`
- `sublet request|list|show|approve|reject|activate|end|cancel|invoice|report`
- `storm event|events|warning|passed|cancel|generate|actions|done|skip|readiness|report`
- `membership tier-add|tiers|join|list|renew|cancel|guest-pass|expire|discount|report`

- `bank add-line|lines|auto-match|match|ignore|report`
- `incident report-new|list|show|note|investigate|resolve|close|open|overdue|report`
- `tender spot-add|spots|spot-status|assign|assignments|end|cancel|invoice|report`
- `visitor register|list|show|assign|arrive|depart|cancel|invoice|report`

- `actor register|list|show|role|deactivate|reactivate|set-token|clear-token|strict|report`
  — `set-token --name NAME --token TOKEN [--expires-on YYYY-MM-DD]`
  sets or rotates a token (only its hash is stored); the expiry is the
  last date it is valid, and rotating without one clears the previous
  expiry. `clear-token --name NAME` removes the token and expiry.
  Both are admin actions in strict mode, and an expired token is
  refused with `actor_token_expired` until an admin rotates or clears
  it. `actor report` counts `tokens_set` and `tokens_expired`.
- `survey add|list|show|finding|finalize|summary|latest|report`
- `parking zone-add|zones|zone-status|issue|permits|show|end|cancel|invoice|occupancy|report`

- `claim file|list|show|review|approve|deny|pay|payments|close|report`
- `comm log|list|show|done|due|preference|set-preference|report`
- `quote create|list|show|accept|expire|convert|report`
- `inspection schedule|list|show|item|complete|resolve-item|overdue|due|report`

- `giftcard issue|list|show|redeem|cancel|expire|redemptions|report`
- `loyalty earn|redeem|adjust|account|accounts|events|report`
- `weather record|list|daily|gale-days|report`
- `rental equipment-add|equipment|equipment-status|book|list|show|checkout|return|cancel|invoice|overdue|report`

- `cleaning plan-add|plans|generate|jobs|show|complete|skip|cancel|invoice|overdue|report`
- `patrol route-add|routes|start|list|show|checkpoint|checks|complete|abandon|report`
- `shop product-add|products|restock|low-stock|sell|sales|show|refund|report`
- `ice-bait item-add|items|item-status|price|receive|batches|expire|discard|sell|sales|show|refund|invoice|report`
- `laundry machine-add|machines|machine-status|start|cycles|show|complete|cancel|complete-due|invoice|report`

- `fuel-price set|list|on|report`
- `tide record|list|next|range|report`
- `budget set|list|expense|expenses|actual|overspent|yearly`
- `asset register|list|show|book-value|schedule|dispose|report`

- `dredging project-add|list|show|start|log|logs|complete|cancel|report`
- `water record|list|show|monthly|alerts`
- `buoy add|list|show|status|inspect|inspections|defect|defects|resolve|schedule-work|work-jobs|start-work|complete-work|cancel-work|overdue|report`

  Navigation buoys: inspections fix the next due date from each
  buoy's interval and can raise a defect; completing repair work
  linked to a defect resolves it; a buoy with open defects or
  pending work cannot be removed.
- `cart add|list|show|checkout|checkouts|return|lost|overdue|report`
- `ferry route-add|routes|schedule-trip|trips|show|book|tickets|board|depart|complete|cancel|report`

- `diving schedule-job|list|show|complete|invoice|overdue|report`
- `sail-repair receive|list|show|start|ready|collect|invoice|report`
- `transport book|list|show|start|deliver|invoice|report`
- `wifi plan-add|plans|issue|list|show|check-voucher|usage|revoke|expire|report`

- `engine schedule-job|list|show|complete|invoice|overdue|due|report`
- `outboard add-motor|motors|show-motor|motor-status|schedule-job|list|show|receive|start|ready|collect|cancel|invoice|overdue|due|report`

  Outboard motor servicing: motors are registered by normalised
  serial number to their owner, one bench job may be open per
  motor, custody moves scheduled to received to in progress to
  ready to collected, labour/parts/consumables/disposal invoice
  as separate lines once, and a completed annual service resets
  the 100-hour / twelve-month service clock.
- `rigging schedule-job|list|show|add-item|items|complete|invoice|overdue|report`
- `electronics schedule-job|list|show|complete|warranty|invoice|overdue|report`
- `valeting package-add|packages|book|list|show|complete|invoice|overdue|report`
- `pressure-wash add-unit|units|show-unit|unit-status|reprice|quote|book|list|show|start|complete|cancel|invoice|overdue|report`

  Pressure washing: units are rated in bar, each surface (hull,
  deck, pontoon, canopy) has a maximum safe pressure and a rate
  per square metre, jobs occupy half-open windows on both the
  unit and the vessel, detergent is billed as used at completion,
  and invoicing happens once with wash, setup, and detergent lines.
- `solar-clean add-array|arrays|show-array|array-status|reprice|quote|book|list|show|start|complete|cancel|invoice|overdue|report`

  Solar panel cleaning: arrays belong to a customer (vessel-mounted
  arrays name that customer's vessel; roof, canopy, and ground
  arrays do not), a job books a half-open window for at most the
  array's panel count by dry, wet, or deionised method at a method
  multiplier over the snapshotted per-panel rate, completion
  records panels cleaned, water used (none for dry, some for wet),
  and measured output before and after within rated capacity, and
  invoicing happens once with cleaning and setup lines.

- `pilotage book|list|show|complete|invoice|report`
- `towage book|list|show|start|deliver|invoice|overdue|report`
- `crane add|list|show|status|book|lifts|show-lift|quote|start|complete|cancel|invoice|overdue|report`

  Harbour crane lifts: cranes are rated in tonnes, a lift books a
  half-open time slot for a vessel of declared weight in kilograms
  (over capacity refused), priced as a frozen base fee plus billed
  tonnes, invoiced once when completed.
- `helipad add|list|show|status|book|bookings|show-booking|quote|weather-check|land|depart|cancel|invoice|overdue|report`

  Marina helipad bookings: pads are rated by maximum aircraft
  weight with wind, gust and visibility limits; a booking holds a
  half-open slot at a frozen landing fee plus hourly parking rate,
  landing is refused while the recorded weather is outside the pad
  limits, and departure prices the actual stay, overstay included,
  invoiced once.
- `harbour-dues rate-set|rates|open-charge|list|show|close-charge|invoice|open-charges|report`
- `salvage open-case|list|show|award|settle|invoice|report`

- `antifouling schedule-job|list|show|complete|invoice|overdue|report`
- `carpentry schedule-job|list|show|complete|invoice|overdue|report`
- `plumbing schedule-job|list|show|complete|invoice|overdue|report`
- `upholstery receive|list|show|start|ready|collect|invoice|report`

- `shuttle schedule-run|list|show|book|bookings|board|depart|report`
- `water-taxi add-boat|boats|show-boat|boat-status|reprice|schedule|trips|show-trip|book|bookings|show-booking|board|cancel-booking|depart|complete|cancel-trip|invoice|report` — pier-to-pier seat bookings at a snapshotted fare per seat; named bookings invoice once, walk-ups pay at the pier.
- `bike add|list|show|hire|hires|return|status|overdue|report`
- `kayak add|list|show|hire|hires|return|status|report`
- `fishing issue|list|show|check-permit|log-catch|catches|revoke|expire|report`

- `paddleboard add|list|show|hire|hires|return|status|overdue|report`
- `dinghy add|list|show|book|hires|pickup|return|cancel-hire|status|overdue|report`
- `tour add|list|show|schedule|departures|book|tickets|board|depart|report`
- `boat-show create|list|show|reserve|stands|confirm|invoice|cancel-stand|report`

- `jetski add|list|show|hire|hires|return|refuel|status|overdue|report`
- `parasail schedule|list|show|book|bookings|board|depart|report`
- `ramp add|list|show|status|schedule|slots|book|permits|check-in|launch|cancel|cancel-slot|invoice|report`
- `picnic add-area|areas|show-area|area-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report`
- `gym add-room|rooms|show-room|room-status|add-equipment|equipment|show-equipment|equipment-status|book|list|show|cancel|complete|invoice|report` — shared-capacity fitness rooms; `--members-only` rooms require an active membership covering the booking date, and `book --equipment CODE:QUANTITY` (repeatable) reserves equipment units for the window.
- `clubhouse add-room|rooms|show-room|room-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|add-catering-item|catering-items|show-catering-item|catering-status|reprice-catering|add-catering|remove-catering|catering-lines|invoice|report`
- `courtesy add|list|show|status|refuel|book|bookings|show-booking|check-out|return|cancel|invoice|overdue|report`
- `sauna add-room|rooms|show-room|room-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive sauna/steam room hire (max 3 hours); `--kind sauna|steam` with `--temperature-c` held to that kind's operating range, held deposits.
- `pool add-lane|lanes|show-lane|lane-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive swimming pool lane hire (max 4 hours); `--length-m`, `--depth-cm` and `--temperature-c` held to plausible lane ranges, held deposits.
- `court add-court|courts|show-court|court-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive tennis/padel court hire (max 4 hours); `--kind tennis|padel` with kind-checked `--surface`, padel doubles only, unlit courts close at 19:00 unless `--floodlit`, racket and ball-tube hire lines, held deposits.
- `bowling add-lane|lanes|show-lane|lane-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive bowling lane hire (max 3 hours); `--kind tenpin|duckpin` with `--pinsetter freefall|string`, 1–6 players, `--games`, shoe hire lines, `--bumpers` only on bumper-fitted lanes, held deposits.
- `arcade add-room|rooms|show-room|room-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive arcade/game/VR room hire (max 4 hours); `--kind arcade|games|vr`, `--machines`, `--minimum-age` checked against `--youngest-age`, token-pack lines, held deposits.
- `karaoke add-room|rooms|show-room|room-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive karaoke room hire (max 5 hours); `--kind standard|party|vip`, `--microphones`/`--screens`/`--songs`, `--soundproof` rooms may run past the 23:00 curfew, refreshment-pack lines, held deposits.
- `hot-tub add-tub|tubs|show-tub|tub-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive hot tub hire (max 4 hours); `--kind cedar|acrylic|inflatable` with `--jet-seats`, `--jets`, `--volume-litres` (at least 150 litres per guest), `--max-temperature-c` held to 32–40 C and `--cover hard|soft|none`, `--youngest-age` at least 5, `--temperature-c` no hotter than the tub, jet-seat and towel gates, towel hire lines, held deposits.
- `recording add-studio|studios|show-studio|studio-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive recording studio hire (max 12 hours); `--kind live|vocal|podcast|production` with `--input-channels`, `--headphone-mixes` and `--isolation-booths`, `--purpose tracking|overdub|mixing|mastering|podcast` (mastering in production studios only, mixing/mastering book the `--engineer` and declare `--tracks`), channel/mix/booth gates, engineer and finished-track lines, held deposits.
- `library add-room|rooms|show-room|room-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive library reading room hire (max 8 hours); `--kind silent|group|children` with `--desks`, `--outlets` and `--collection-items`, `--purpose reading|study|research|meeting` (meetings in group rooms only), desk/outlet/reserved-item gates, printing lines, held deposits.
- `yoga add-studio|studios|show-studio|studio-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive yoga studio hire (max 3 hours); `--kind indoor|outdoor|rooftop` with `--mats`, `--props`, `--heated` and `--temperature-c` held to the heated/unheated range, `--style hatha|vinyasa|yin|restorative|hot|prenatal` (hot yoga in heated studios only), `--level`, mat/prop gates, mat hire lines, held deposits.
- `pilates add-studio|studios|show-studio|studio-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive pilates studio hire (max 2 hours); `--kind mat|reformer|mixed` held to the installed `--reformers`, `--chairs` and `--barrels`, `--focus mat|reformer|chair|barrel` (an apparatus focus puts every participant on that apparatus, a mat focus uses none), `--level` (advanced classes name an `--instructor`), reformer hire lines, held deposits.
- `escape-room add-room|rooms|show-room|room-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive escape room sessions booked for exactly the room's `--duration-minutes` (30–120); `--kind mystery|horror|adventure|family` with `--difficulty`, `--puzzles`, `--min-players` and `--minimum-age` checked against `--players`/`--youngest-age`, hard rooms gate `--experience`, `--live-actor` rooms take `--actor-requested`, hint/photo/actor lines, held deposits.
- `dance add-studio|studios|show-studio|studio-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive dance studio hire (max 3 hours); `--kind ballet|ballroom|contemporary|street` held to its `--floor sprung|marley|parquet` and `--barre-places`, `--style` must match the studio kind (pointe is ballet-only, advanced-only, names an `--instructor`, every dancer at the barre), `--level`, barre/shoe gates, shoe hire lines, held deposits.
- `photo-studio add-studio|studios|show-studio|studio-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive photo studio hire (max 10 hours); `--kind daylight|studio|darkroom|product` (product studios carry a backdrop, darkrooms no strobes) with `--backdrops`, `--strobes` and `--changing-rooms`, `--purpose portrait|product|fashion|family|headshot` (product shoots in product studios only, fashion reserves a changing room, `--retouches` need the `--photographer`), backdrop/strobe/changing-room gates, photographer and retouched-image lines, held deposits.
- `massage add-room|rooms|show-room|room-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive massage room hire (max 3 hours); `--kind single|couples|suite` held to its `--tables` count with `--showers`, `--heated-tables`, `--aromatherapy` and `--temperature-c` held to 20–30 C, `--treatment swedish|deep-tissue|sports|hot-stone|prenatal|reflexology` (hot-stone on heated tables only, deep-tissue firm only, prenatal never firm), `--pressure light|medium|firm`, table/shower gates, aromatherapy pack lines, held deposits.
- `spinning add-studio|studios|show-studio|studio-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive spinning studio hire (max 2 hours); `--kind rhythm|endurance|mixed` held to the installed `--bikes`, `--screens` (rhythm and mixed) and `--fans` (endurance and mixed), `--style rhythm|endurance|hiit|recovery` (rhythm and endurance classes need their own or a mixed studio, HIIT is never beginner), `--level` (advanced classes name an `--instructor`), every rider rides a bike (`--bikes-used` equals `--riders`), heart-rate monitor and shoe hire lines, held deposits.
- `climbing add-wall|walls|show-wall|wall-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive climbing wall hire (max 3 hours); `--kind boulder|top-rope|lead|mixed` held to its `--height-cm` (boulder 250–500 with no `--auto-belays`, roped 600–2000 with at least one) and `--routes`, `--discipline boulder|top-rope|lead` must be one the wall is built for (roped sessions harness every climber, bouldering uses no ropes, beginner lead names an `--instructor`), `--level`, `--youngest-age` (nobody under five), route/auto-belay/harness/shoe gates, harness and shoe hire lines, held deposits.
- `squash add-court|courts|show-court|court-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive squash court hire (max 2 hours); `--kind singles|doubles` held to its `--width-cm` (singles 600–680, doubles 760–850), `--back-wall glass|plaster` (glass carries `--spectator-seats`), `--floor`, `--air-conditioned`, `--format singles|doubles` is exactly two or four `--players` (doubles needs the wide court), `--purpose match|practice|coaching` (coaching names its `--coach`), `--scoring par-11|english-9`, `--best-of 3|5` (best-of-five needs an hour), `--youngest-age` (a junior puts every player in protective eyewear), racket/ball/eyewear gates and hire lines, held deposits.
- `martial-arts add-studio|studios|show-studio|studio-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive martial arts studio hire (max 3 hours); `--kind tatami|ring|cage|mixed` held to its `--mat-area-sqm` (tatami/mixed at least 30), `--heavy-bags` (ring/cage/mixed carry at least one) and `--allows-sparring` (a cage always allows it, sparring studios lend `--glove-pairs` and `--shin-guard-sets`), `--discipline karate|judo|taekwondo|boxing|muay-thai|jiu-jitsu|aikido|kung-fu|mma` must be one the studio is built for (grappling needs four square metres of mat per student), `--level` (advanced classes name an `--instructor`), `--youngest-age` (nobody under five, nobody under twelve spars), `--sparring` only where allowed, never beginner, under a named instructor with every student in gloves and shin guards, bag/glove/shin-guard gates, glove and shin-guard hire lines, held deposits.
- `boxing add-ring|rings|show-ring|ring-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive boxing ring hire (max 3 hours); `--kind competition|training|fitness` held to its `--size-cm` canvas (competition 500–610 with four `--ropes`, training 400–499, fitness 300–399), `--format sparring|bout|technical|fitness` (contact formats name a `--coach` and put every boxer in gloves and headgear, a bout is two non-beginner boxers in a competition ring, sparring never in a fitness ring, fitness work uses no headgear), `--level`, `--youngest-age` (nobody under eight boxes, nobody under twelve spars), `--rounds` must fit the window at three minutes a round plus a minute's rest, glove/headgear gates and hire lines, held deposits.
- `rowing add-studio|studios|show-studio|studio-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive rowing erg studio hire (max 2 hours); `--kind air|water|mixed` held to the installed `--air-ergs` and `--water-ergs` (air studios carry only air ergs, water only water, mixed at least one of each) with `--sliders` and `--screens`, `--format steady|intervals|test|race|technique` (steady at no more than 24 strokes a minute, intervals at 24 or more, a race at 28 or more, test and race pieces declare a `--target-split-seconds` and no other format may, a race is a crew of at least two non-beginner rowers under a named `--coach` in front of a screen, technique names its coach), `--level` (advanced sessions name their coach), `--youngest-age` (nobody under ten), every rower rows an erg (`--ergs-used` equals `--rowers`), slider, heart-rate monitor and seat pad gates and hire lines, held deposits.
- `fencing add-hall|halls|show-hall|hall-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive fencing hall hire (max 4 hours); `--kind foil|epee|sabre|mixed` with `--pistes` (capacity at most two fencers per piste), `--floor`, `--electric` (scoring boxes only on electric pistes), `--weapon foil|epee|sabre` must be one the hall carries, `--format bout|lesson|training|tournament` (a bout is two masked, jacketed fencers on an electric piste, a lesson and a tournament name their `--coach`, a tournament fields at least four fencers), `--level` (advanced sessions name their coach), `--youngest-age` (nobody under seven fences, nobody under ten fences sabre), two fencers share a piste (`--pistes-used` at least one per pair, `--scoring-boxes-used` at most one per piste), mask/jacket/weapon gates and hire lines, held deposits.
- `archery add-range|ranges|show-range|range-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive archery range hire (max 3 hours); `--kind indoor|outdoor|field` held to its `--max-distance-m` (indoor 10–25 with no `--floodlit`, field 20–60, outdoor 30–90; an unlit outdoor or field range closes at 19:00), `--lanes`, `--target-faces`, `--discipline recurve|compound|barebow|longbow`, `--purpose practice|coaching|competition` (coaching and competition name their `--instructor`), `--level` (beginners shoot at most 30 m under a named instructor, every beginner in an arm guard), `--distance-m` never past the range maximum, `--youngest-age` (nobody under eight shoots, juniors under twelve shoot under a named instructor), lane/bow/arm-guard/target-face gates and hire lines, held deposits.
- `badminton add-court|courts|show-court|court-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive badminton court hire (max 3 hours); `--kind indoor|outdoor` held to its `--ceiling-cm` (indoor 760–1500, outdoor none) and `--surface sprung-wood|synthetic|acrylic` (sprung wood and `--air-conditioned` indoors only), `--format singles|doubles|mixed-doubles` is exactly two or four `--players`, `--purpose match|practice|coaching` (coaching names its `--coach`), `--scoring rally-21|rally-15`, `--best-of 3|5` (best-of-five needs an hour), `--shuttle-type feather|nylon` (feather indoors only), `--wind-knots` (outdoors only, at most 15), racket/shuttle/shoe gates and hire lines, held deposits.
- `basketball add-court|courts|show-court|court-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive basketball court hire (max 4 hours); `--kind indoor|outdoor` and `--court-size full|half` held to `--capacity`, `--length-cm` and `--hoops` (full 2400–3000 with two hoops, half 1200–1600 with one), `--surface maple|synthetic|asphalt|concrete` (maple indoors only, asphalt and concrete outdoors), `--ceiling-cm` (indoor 700–1500, outdoor none), `--floodlit` (outdoors only; an unlit outdoor court closes at 19:00), `--scoreboard` and `--shot-clock` (a shot clock needs a scoreboard), `--format 3x3|5v5|shootaround` (3x3 at least six `--players` on one hoop, 5v5 at least ten on two hoops and the full court), `--purpose match|practice|coaching|tournament` (coaching and advanced play name their `--coach`, a tournament names its `--referee`, a match needs a scoreboard and a tournament a shot clock), `--periods` and `--period-minutes 8|10|12` (a match or tournament is four periods and the window holds the game clock plus breaks), `--ball-size youth|women|men` held to `--youngest-age` (nobody under five, under-twelves on a youth ball under a named coach, under-fourteens not on the men's ball), `--wind-knots` (outdoors only, at most 20), ball/bib/shoe gates and hire lines, held deposits.
- `volleyball add-court|courts|show-court|court-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive volleyball court hire (max 4 hours); `--kind indoor|beach|outdoor` held to its `--surface sprung-wood|synthetic|sand|acrylic` (hall floors indoors, sand on the beach, acrylic outdoors), `--ceiling-cm` (indoor 700–1500, otherwise none), `--floodlit` (outdoors only; an unlit beach or outdoor court closes at 19:00) and `--net-height-cm` set for a division (210/224/235/243), `--format pairs|triples|fours|sixes` is exactly four, six, eight or twelve `--players` (pairs on the beach only, sixes never on sand), `--purpose match|practice|coaching|tournament` (coaching and tournaments name their `--coach`, a tournament is not beginner play), `--scoring rally-25|rally-21|rally-15` (beach sets rally-21, hall sets rally-25 or rally-15), `--best-of 3|5` (best-of-five is sixes with at least 90 minutes), `--division men|women|mixed|junior` must match the court net (the junior division declares a youngest player under eighteen), `--level` (advanced play names its coach), `--youngest-age` (nobody under eight, juniors under fourteen under a named coach), `--wind-knots` (outdoors only, at most 20), ball/knee-pad/shoe gates (a beach court lends no shoes) and hire lines, held deposits.
- `dodgeball add-court|courts|show-court|court-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive dodgeball court hire (max 3 hours); `--kind indoor|outdoor` held to its `--surface sprung-wood|synthetic|acrylic|asphalt` (hall floors indoors, hard courts outdoors), `--ceiling-cm` (indoor 500–1200, outdoor none), `--floodlit` (outdoors only; an unlit outdoor court closes at 19:00), `--format trios|quartets|sixes|eights` is exactly six, eight, twelve or sixteen `--players`, `--purpose match|practice|coaching|tournament` (coaching and tournaments name their `--coach`, a tournament also its `--referee`, fields sixes and is not beginner play), `--ball-type foam|cloth|rubber` (juniors under fourteen and beginners throw foam only, a rubber ball is refused outdoors), `--best-of 3|5|7` (best-of-seven needs at least 60 minutes), `--level` (advanced play names its coach), `--youngest-age` (nobody under six, juniors under twelve under a named coach), `--wind-knots` (outdoors only, at most 15), ball gates (a match puts at least three balls in play, sixes and eights five), knee-pad/bib/shoe gates and hire lines, held deposits.
- `pickleball add-court|courts|show-court|court-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive pickleball court hire (max 3 hours); `--kind indoor|outdoor` held to its `--surface synthetic|acrylic|concrete` (concrete outdoors, synthetic indoors), `--ceiling-cm` (indoor 500–1200, outdoor none), `--floodlit` (outdoors only; an unlit outdoor court closes at 19:00), `--net-type portable|permanent`, `--format singles|doubles|mixed-doubles` is exactly two or four `--players`, `--purpose match|practice|coaching|tournament` (coaching names its `--coach`, a tournament its `--referee` and is not beginner play), `--scoring rally-11|rally-15|rally-21` with `--best-of 1|3|5` (a single game is rally-15/21, a series rally-11, best-of-five needs 90 minutes), `--level` (advanced play names its coach), `--youngest-age` (nobody under six, juniors under twelve under a named coach), `--ball-type indoor|outdoor` held to the court kind, `--wind-knots` (outdoors only, at most 15), paddle/ball/shoe gates and hire lines, held deposits.
- `handball add-court|courts|show-court|court-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive handball court hire (max 4 hours); `--kind indoor|beach|outdoor` and `--court-size full|beach|half` held to `--capacity`, `--length-cm` and `--goals` (full 3800–4200 with two goals, beach 2500–2900 on sand, half 1900–2200 with one), `--surface wood|synthetic|sand|asphalt` (wood indoors only, sand on the beach, asphalt outdoors), `--ceiling-cm` (indoor 700–1500, otherwise none), `--floodlit` (beach and outdoors only; an unlit beach or outdoor court closes at 19:00), `--scoreboard`, `--suspension-clock` (needs a scoreboard) and `--resin-allowed` (indoors only), `--format 7v7|6v6|beach-4v4|goalkeeper-practice` (7v7 at least fourteen `--players` on the full court, 6v6 at least twelve, beach-4v4 at least eight on sand, goalkeeper practice at one goal and never competitive), `--purpose match|practice|coaching|tournament` (coaching and advanced play name their `--coach`, a tournament names its `--referee` and `--timekeeper`, is not beginner play, needs a scoreboard and a suspension clock), `--periods` and `--period-minutes 10|15|20|25|30` (a match or tournament is two periods, the beach game ten-minute periods, and the window holds the game clock plus breaks), `--defense 6-0|5-1|3-2-1|man-to-man|none` (3-2-1 is coached, beach defends man-to-man, goalkeeper practice declares none), `--resin-used` only where allowed, `--ball-size size-0|size-1|size-2|size-3` held to `--youngest-age` (nobody under six, under-twelves on a size-0/1 ball under a named coach, under-sixteens not on the size-3 ball), `--wind-knots` (beach and outdoors only, at most 20), ball/bib/shoe/goalkeeper-glove gates (a beach court lends no shoes) and hire lines, held deposits.
- `futsal add-court|courts|show-court|court-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive futsal court hire (max 4 hours); `--kind indoor|outdoor` and `--court-size international|standard|training` held to `--capacity`, `--length-cm`, `--width-cm` and `--goals` (international 3800–4200 by 2000–2500, standard 3000–3700 by 1600–1950, training 2000–2900 by 1200–1550), `--surface wood|synthetic|asphalt|concrete` (wood indoors only, asphalt and concrete outdoors), `--ceiling-cm` (indoor 600–1500, outdoor none), `--floodlit` (outdoors only; an unlit outdoor court closes at 19:00), `--scoreboard` and `--foul-board` (a foul board needs a scoreboard), `--format 5v5|4v4|3v3|shooting` (5v5 at least ten `--players` and never on a training court, shooting at one goal and never competitive), `--purpose match|practice|coaching|tournament` (coaching and advanced play name their `--coach`, a match names its `--referee`, a tournament is 5v5 on the international court with a distinct `--second-referee`, a scoreboard and a foul board), `--division men|women|mixed|junior` (the junior division declares a youngest player under eighteen), `--halves` and `--half-minutes 10|15|20` (a match or tournament is two halves of 15 or 20 and the window holds the stopped clock plus breaks), `--foul-limit` (five accumulated fouls in a match or tournament), `--extra-time-minutes 0|5|10` (tournament only), `--ball-size junior|standard` held to `--youngest-age` (nobody under six, under-twelves on a junior ball, under-fourteens coached over shorter halves), `--wind-knots` (outdoors only, at most 20), ball/bib/shoe/goalkeeper-glove gates and hire lines, held deposits.
- `lacrosse add-field|fields|show-field|field-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive lacrosse field hire (max 4 hours); `--kind outdoor|indoor|box` held to `--capacity`, `--length-cm` and `--width-cm` (outdoor 9000–11000 by 5500–6000, indoor 6000–8000 by 3000–4000, box 5500–6100 by 2400–2600), `--surface grass|turf|sport-court|concrete` (grass outdoors, concrete in the box), `--ceiling-cm` (indoor and box 600–1500, outdoor none), `--floodlit` (outdoors only; an unlit outdoor field closes at 19:00), `--scoreboard`, `--shot-clock` (needs a scoreboard) and `--boards` (the box only, and a box needs them), `--format tens|sevens|sixes|box` is exactly twenty, fourteen or twelve `--players` (tens outdoors, box in the box, short formats never in the box), `--purpose match|practice|coaching|tournament` (coaching and tournaments name their `--coach`, a match or tournament its `--referee`, a tournament is tens or box, is not beginner play, and needs a scoreboard and shot clock), `--division men|women|mixed|junior` and `--contact full|limited|no-contact` (full contact is the men's game from fourteen, every full-contact player helmeted), `--periods` and `--period-minutes 8|10|12|15` (a match or tournament is four quarters of 10, 12 or 15 and the window holds the breaks), `--youngest-age` (nobody under six, juniors under twelve under a named coach), `--wind-knots` (outdoors only, at most 25), ball/stick/helmet/glove/goalie-set gates and hire lines, held deposits.
- `softball add-diamond|diamonds|show-diamond|diamond-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive softball diamond hire (max 4 hours); `--kind slow-pitch|fast-pitch|youth` held to `--capacity`, `--base-distance-m` and `--fence-distance-m` in non-overlapping ranges (youth 15–17 m bases and a 40–55 m fence, fast-pitch 18–19 and 56–70, slow-pitch 20–22 and 71–90), `--surface grass|turf|clay`, `--floodlit` (an unlit diamond closes at 19:00), `--scoreboard`, `--backstop` and `--dugouts` (a competitive game needs a backstop and two dugouts, a tournament a scoreboard), `--format ten-a-side|nine-a-side|batting-practice` (ten-a-side at least twenty `--players` on a slow-pitch diamond, nine-a-side at least eighteen on fast-pitch or youth, batting practice never competitive), `--purpose match|practice|coaching|tournament` (coaching and advanced play name their `--coach`, a match names its `--umpire`, a tournament names a distinct `--scorekeeper` and is not beginner play), `--division men|women|mixed|junior` (mixed is slow-pitch only, the junior division declares a youngest player aged 8 to 17), `--innings 5|7` (a competitive window holds the innings plus breaks), `--ball-size 11-inch|12-inch` held to the diamond and `--youngest-age` (nobody under eight, under-twelves coached on the 11-inch ball), `--wind-knots` (at most 25), bat/glove/helmet/ball gates and hire lines, held deposits.
- `rugby add-pitch|pitches|show-pitch|pitch-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive rugby pitch hire (max 5 hours); `--kind union|league|sevens` held to `--capacity`, `--length-cm`, `--width-cm` and `--posts` (union 9400–10000 by 6800–7000, league 8800–10000 by 6400–6700, sevens 6000–8000 by 4500–6000 with one or two sets of posts), `--surface grass|hybrid|artificial`, `--floodlit` (an unlit pitch closes at 19:00), `--scoreboard` and `--padded-posts` (a match or tournament needs both), `--format 15s|13s|10s|7s|touch` (15s at least thirty `--players` on a union pitch, 13s at least twenty-six on a league pitch, 10s and 7s on a union or sevens pitch, touch anywhere with no scrums, lineouts or posts), `--purpose match|practice|coaching|tournament` (coaching and advanced play name their `--coach`, a match names its `--referee`, a tournament also names a distinct `--touch-judge` and is not beginner play), `--division men|women|mixed|junior` (the junior division declares a youngest player under eighteen), `--halves` and `--half-minutes` held to the format (a match or tournament is two halves and the window holds the game clock plus breaks), `--scrums contested|uncontested|none` (contested scrums are supervised, never beginner play and start at thirteen), `--lineouts-used` (never in touch, league or beginner play), `--ball-size size-3|size-4|size-5` held to `--youngest-age` (nobody under six, under-tens on a size-3 ball, under-fifteens on a size-4, from fifteen a size-5), `--wind-knots` (at most 30), ball/bib/headguard/mouthguard/boot gates and hire lines, held deposits.
- `field-hockey add-pitch|pitches|show-pitch|pitch-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive field hockey pitch hire (max 4 hours); `--kind outdoor|indoor` and `--pitch-size full|half|training` held to `--capacity`, `--length-cm`, `--width-cm` and `--goals` (full 8500–9200 by 5000–5600 with two goals, half 4500–4700, training 2500–4400; indoor is training-size synthetic), `--surface water-based|sand-dressed|hybrid|synthetic`, `--ceiling-cm` (indoor 500–1200, otherwise none), `--floodlit` (outdoors only; an unlit outdoor pitch closes at 19:00), `--scoreboard`, `--video-umpire` (needs a scoreboard), `--watering-system` (water-based and hybrid turf only) and `--dugouts`, `--format 11v11|7v7|5v5|goalkeeper-practice` (11v11 at least twenty-two `--players` on the full pitch, 7v7 at least fourteen on at least a half pitch, 5v5 at least ten, goalkeeper practice at one goal and never competitive), `--purpose match|practice|coaching|tournament` (coaching and advanced play name their `--coach`, a match names its `--umpire`, a tournament is 11v11, names a distinct `--second-umpire`, is not beginner play, and needs a scoreboard and video umpire; a water-based pitch is `--pitch-watered` for a match), `--division men|women|mixed|junior|masters` (junior declares a youngest player aged 6 to 17, masters from thirty-five), `--quarters` and `--quarter-minutes 10|12|15` (a match or tournament is four quarters, 11v11 quarters fifteen minutes, under-twelve quarters at most twelve, and the window holds the game clock, `--extra-time-minutes` and breaks), `--youngest-age` (nobody under six, juniors under twelve under a named coach), `--wind-knots` (outdoors only, at most 25), ball/stick/shin-guard/bib/goalkeeper-kit gates and hire lines, held deposits.
- `baseball add-diamond|diamonds|show-diamond|diamond-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive baseball diamond hire (max 5 hours); `--kind regulation|intermediate|youth` held to `--capacity`, `--base-distance-m`, `--mound-distance-m` and `--fence-distance-m` in non-overlapping ranges (youth 18–19 m bases, a 13–14 m mound and a 55–70 m fence, intermediate 21–23, 15–17 and 71–90, regulation 27–28, 18–19 and 91–125), `--surface grass|turf|clay`, `--floodlit` (an unlit diamond closes at 19:00), `--scoreboard`, `--backstop`, `--dugouts`, `--bullpens` and `--batting-cages` (a competitive game needs a backstop and two dugouts, a tournament a scoreboard and a bullpen, pitching practice a bullpen), `--format nine-a-side|batting-practice|pitching-practice` (nine-a-side at least eighteen `--players`, the practice formats never competitive), `--purpose match|practice|coaching|tournament` (coaching and advanced play name their `--coach`, a match names its `--umpire`, a tournament names a distinct `--base-umpire` and is not beginner play), `--division men|women|mixed|junior` (a youth diamond hosts juniors only, juniors never play regulation, the junior division declares a youngest player aged 8 to 17), `--innings 6|7|9` held to the diamond in a competitive game (six youth, seven intermediate, nine regulation) with a window that holds the innings plus breaks, `--bat-material wood|composite|aluminium` (regulation competitive play is wood only, an intermediate tournament never aluminium), `--designated-hitter` (intermediate or regulation competitive play), `--mercy-rule-runs 0|8|10|12|15` (competitive only), `--pitch-limit` held to `--youngest-age` (nobody under eight, juniors under thirteen coached with a limit of at most 75, under-eighteens at most 95), `--wind-knots` (at most 25), bat/glove/helmet/catcher-kit/ball/pitching-machine gates (a machine is batting-practice equipment that needs a cage) and hire lines, held deposits.
- `gaelic-football add-pitch|pitches|show-pitch|pitch-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive gaelic football pitch hire (max 5 hours); `--kind full|reduced|training` held to `--capacity`, `--length-cm`, `--width-cm` and `--goals` (full 13000–14500 by 8000–9000, reduced 10000–12900 by 6500–7900, training 7000–9900 by 4500–6400 with one or two goals), `--surface grass|hybrid|artificial`, `--floodlit` (an unlit pitch closes at 19:00), `--scoreboard`, `--goal-nets` (a match or tournament needs nets, a tournament a scoreboard) and `--dugouts`, `--format 15-a-side|13-a-side|11-a-side|7-a-side` (15-a-side at least thirty `--players` on a full pitch, 13-a-side at least twenty-six on a full or reduced pitch, 11-a-side and 7-a-side anywhere the party fits), `--purpose match|practice|coaching|tournament` (coaching and advanced play name their `--coach`, a match names its `--referee`, a tournament is 15-a-side or 13-a-side with a distinct `--linesman` and is not beginner play), `--division men|women|mixed|junior` (the junior division declares a youngest player under eighteen, the women's game uses a size-4 ball), `--halves` and `--half-minutes` held to the format (a match or tournament is two halves and the window holds the game clock, `--extra-time-minutes 0|10|20` in a tournament, plus breaks), `--advanced-mark` (senior 15-a-side competitive play), `--sin-bin` (competitive play timed by a named `--timekeeper`), `--ball-size size-3|size-4|size-5` held to `--youngest-age` (nobody under six, under-twelves on a size-3 ball, under-sixteens on a size-4, from sixteen a size-5), `--wind-knots` (at most 25), every competitive player mouthguarded, ball/bib/glove/mouthguard/boot gates and hire lines, held deposits.
- `cricket add-ground|grounds|show-ground|ground-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive cricket ground hire (max 8 hours); `--kind oval|junior|indoor` held to `--capacity`, `--boundary-m` and `--pitch-length-cm` in non-overlapping ranges (indoor 10–34 m boundary and a 1000–1399 cm pitch, junior 35–54 and 1400–1899, oval 55–90 and 1900–2100), `--surface grass|hybrid|artificial|synthetic` (synthetic indoors only), `--ceiling-cm` (indoor 600–1500, otherwise none), `--floodlit` (outdoors only; an unlit ground closes at 19:00), `--scoreboard`, `--pitch-covers`, `--sightscreens` (a competitive outdoor game needs two, a tournament a scoreboard) and `--nets` (an indoor ground carries at least one), `--format eleven-a-side|eight-a-side|six-a-side|nets-practice` (eleven-a-side at least twenty-two `--players` on the oval, eight-a-side at least sixteen on an oval or junior ground, six-a-side at least twelve anywhere, nets practice never competitive and hires a `--nets-used`), `--purpose match|practice|coaching|tournament` (coaching and advanced play name their `--coach`, a match names its `--umpire`, a tournament names a distinct `--second-umpire` and `--scorer` and is not beginner play), `--division men|women|mixed|junior` (the junior division declares a youngest player aged 6 to 17), `--overs 10|20|40|50` held to the format and `--innings 1|2` (a competitive game is two innings and the window holds the overs at four minutes an over plus breaks), `--ball-type leather|synthetic|tennis` held to `--youngest-age` (nobody under six, under-tens on the tennis ball, under-fourteens on the synthetic ball under a named coach, from fourteen the leather ball, never indoors or for beginners and faced in helmets), `--wind-knots` (outdoors only, at most 30), bat/pad/glove/helmet/stump/ball gates and hire lines, held deposits.
- `netball add-court|courts|show-court|court-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive netball court hire (max 4 hours); `--kind indoor|outdoor` and `--court-size full|half` held to `--capacity`, `--length-cm`, `--width-cm` and `--goal-posts` (full 2900–3100 with two posts, half 1400–1600 with one), `--surface maple|synthetic|acrylic|asphalt` (maple indoors only, acrylic and asphalt outdoors), `--ceiling-cm` (indoor 700–1500, outdoor none), `--ring-height-cm 260|305` (under-elevens at the lowered ring, a competitive senior game at the senior ring), `--floodlit` (outdoors only; an unlit outdoor court closes at 19:00), `--scoreboard` and `--post-padding` (a match or tournament needs both), `--format seven-a-side|fast5|shooting-practice` (seven-a-side at least fourteen `--players` and Fast5 at least ten, both on the full court with two posts, shooting practice at one post and never competitive), `--purpose match|practice|coaching|tournament` (coaching and advanced play name their `--coach`, a match names its `--umpire`, a tournament a distinct `--second-umpire` and is not beginner play), `--division women|men|mixed|junior` (the junior division declares a youngest player aged 7 to 17), `--quarters` and `--quarter-minutes 6|10|12|15` (a match or tournament is four quarters, Fast5 quarters six minutes, under-twelve quarters at most twelve, `--extra-time-minutes` tournament only, and the window holds the game clock plus breaks), `--ball-size size-4|size-5` held to `--youngest-age` (nobody under seven, under-twelves on the size-4 ball under a named coach), `--wind-knots` (outdoors only, at most 20), ball/bib/shoe gates (a match keeps at least two balls in play) and hire lines, held deposits.
- `australian-football add-oval|ovals|show-oval|oval-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive australian football oval hire (max 5 hours); `--kind full|reduced|training` held to `--capacity`, `--length-cm`, `--width-cm` and `--post-sets` (full 13500–18500 by 11000–15500, reduced 11000–13400 by 8500–10900, training 8000–10900 by 6000–8400 with one or two post sets), `--surface grass|hybrid|artificial`, `--floodlit` (an unlit oval closes at 19:00), `--scoreboard`, `--padded-posts` (a match or tournament needs padded posts), `--siren` (a tournament needs a scoreboard and siren) and `--interchange-benches`, `--format 18-a-side|16-a-side|12-a-side|9-a-side` (18-a-side at least thirty-six `--players` on a full oval, 16-a-side at least thirty-two on a full or reduced oval, 12-a-side and 9-a-side anywhere the party fits), `--purpose match|practice|coaching|tournament` (coaching and advanced play name their `--coach`, a match names its `--field-umpire`, a tournament is 18-a-side or 16-a-side with distinct `--boundary-umpire` and `--goal-umpire` and is not beginner play), `--division men|women|mixed|junior` (the junior division declares a youngest player under eighteen, the women's game uses a size-4 ball), `--contact full-contact|modified|non-contact` (full contact from fourteen, never beginner or 9-a-side play), `--restart centre-bounce|throw-up|ball-up` (a centre bounce restarts competitive play on a full or reduced oval), `--quarters` and `--quarter-minutes` held to the format (a match or tournament is four quarters and the window holds the game clock, `--extra-time-minutes 0|5|10` in a tournament, plus breaks), `--send-off` (competitive play timed by a named `--timekeeper`), `--mercy-rule-points 0|60|90|120` (junior competitive play only), `--ball-size size-2|size-3|size-4|size-5` held to `--youngest-age` (nobody under six, under-nines on a size-2 ball, under-twelves on a size-3, under-sixteens on a size-4, from sixteen a size-5), `--wind-knots` (at most 30), every competitive player mouthguarded, ball/bib/mouthguard/boot/headgear gates and hire lines, held deposits.
- `hurling add-pitch|pitches|show-pitch|pitch-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive hurling pitch hire (max 5 hours); `--kind full|reduced|training` held to `--capacity`, `--length-cm`, `--width-cm` and `--goals` (full 13000–14500 by 8000–9000, reduced 10000–12900 by 6500–7900, training 7000–9900 by 4500–6400 with one or two goals), `--surface grass|hybrid|artificial`, `--floodlit` (an unlit pitch closes at 19:00), `--scoreboard`, `--goal-nets` (a match or tournament needs nets, a tournament a scoreboard and two `--dugouts`), `--format 15-a-side|13-a-side|11-a-side|7-a-side` (15-a-side at least thirty `--players` on a full pitch, 13-a-side at least twenty-six on a full or reduced pitch, 11-a-side and 7-a-side anywhere the party fits), `--purpose match|practice|coaching|tournament` (coaching and advanced play name their `--coach`, a match names its `--referee`, a tournament is 15-a-side or 13-a-side with distinct `--linesman` and `--umpire` and is not beginner play), `--division men|camogie|mixed|junior` (the junior division declares a youngest player under eighteen), `--halves` and `--half-minutes` held to the format (a match or tournament is two halves and the window holds the game clock, `--extra-time-minutes 0|10|20` in a tournament, plus breaks), `--sin-bin` (competitive play timed by a named `--timekeeper`), `--penalty-competition` (a tournament after twenty minutes of extra time), `--sliotar-type first-touch|quick-touch|smart-touch|size-4|size-5` held to `--youngest-age` (nobody under six, under-eights on a first-touch sliotar, under-tens quick-touch, under-twelves smart-touch, under-sixteens and the camogie and beginner game size-4, senior hurling size-5), `--wind-knots` (at most 25), every player helmeted, every competitive player with a hurley, sliotar/hurley/helmet/bib/boot gates and hire lines, held deposits.
- `shinty add-pitch|pitches|show-pitch|pitch-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive shinty pitch hire (max 5 hours); `--kind full|training|indoor` held to `--capacity`, `--length-cm`, `--width-cm` and `--goals` (full 12800–15500 by 6400–7300 with two hails, training 6000–9000 by 3500–5000 with one or two, indoor 3000–4500 by 1800–2500 with two), `--surface grass|hybrid|artificial|synthetic|sport-court` (turf outdoors, hall floors never on the full pitch), `--ceiling-cm` (indoor 500–1200, otherwise none), `--floodlit` (outdoors only; an unlit outdoor pitch closes at 19:00), `--scoreboard` and `--goal-nets` (a match or tournament needs both), `--boards` (indoors only), `--format twelve-a-side|six-a-side|skills-practice` (twelve-a-side at least twenty-four `--players` on the full pitch, six-a-side at least twelve on a training or indoor pitch, skills practice never competitive), `--purpose match|practice|coaching|tournament` (coaching and advanced play name their `--coach`, a match names its `--referee`, a tournament a distinct `--goal-judge` and is not beginner play), `--division men|women|mixed|junior` (the junior division declares a youngest player aged 7 to 17), `--halves` and `--half-minutes 20|25|30|35|40|45` (a match or tournament is two halves, twelve-a-side competitive halves at least forty, a women's competitive half at most forty, six-a-side and junior halves at most thirty, under-fourteen halves at most twenty-five, `--extra-time-minutes 0|10|20` tournament only, and the window holds the game clock plus breaks), `--youngest-age` (nobody under seven, under-fourteens under a named coach, every under-eighteen player helmeted), `--wind-knots` (outdoors only, at most 30), every competitive player carries a caman, ball/caman/helmet/bib/boot/goalkeeper-kit gates (a match keeps at least two balls in play and kits both goalkeepers) and hire lines, held deposits.
- `korfball add-court|courts|show-court|court-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive korfball court hire (max 4 hours); `--kind indoor|outdoor|beach` and `--court-size full|half` held to `--capacity`, `--length-cm`, `--width-cm` and `--korfs` (full 3800–4000 with two korfs, half 1800–2100 with one, the beach always a half court), `--surface maple|synthetic|artificial-grass|acrylic|sand` (maple indoors only, artificial grass and acrylic outdoors, sand on the beach), `--ceiling-cm` (indoor 700–1500, otherwise none), `--korf-height-cm 250|300|350` (under-nines at the lowest korf, under-twelves at the middle one, a competitive senior game at the senior korf), `--floodlit` (outdoors only; an unlit outdoor or beach court closes at 19:00), `--scoreboard`, `--shot-clock` (needs a scoreboard) and `--post-padding` (a match or tournament needs a scoreboard and padded posts, a tournament the 25-second `--shot-clock-seconds`), `--format eight-a-side|four-a-side|mono-korfball|shooting-practice` (eight-a-side at least sixteen `--players` on the full court, four-a-side and mono-korfball at least eight on the half court with mono-korfball never on the beach, shooting practice at one korf and never competitive), `--purpose match|practice|coaching|tournament` (coaching and advanced play name their `--coach`, a match names its `--referee`, a tournament a distinct `--second-referee` and is not beginner play), `--division mixed|junior|masters` (korfball is a mixed-gender game; the junior division declares a youngest player aged 6 to 17, masters play from thirty-five), `--halves` and `--half-minutes 15|20|25|30` (a match or tournament is two halves, eight-a-side halves 25 or 30, the short formats 15 or 20, under-twelve halves at most twenty, `--extra-time-minutes` tournament only, and the window holds the game clock plus breaks), `--ball-size size-4|size-5` held to `--youngest-age` (nobody under six, under-twelves on the size-4 ball under a named coach), `--wind-knots` (outdoors and beach only, at most 20), ball/bib/shoe gates (a match keeps at least two balls in play, beach korfball is barefoot) and hire lines, held deposits.
- `tchoukball add-court|courts|show-court|court-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive tchoukball court hire (max 4 hours); `--kind indoor|outdoor|beach` and `--court-size full|reduced` held to `--capacity`, `--length-cm`, `--width-cm` and `--rebound-frames` (full 3800–4200 by 1800–2200 with two frames, reduced 2400–3400 by 1400–1800 with one or two, beach always reduced), `--surface maple|synthetic|artificial-grass|acrylic|sand` (maple indoors, hard surfaces outdoors, sand on the beach), `--ceiling-cm` (indoor 600–1500, otherwise none), `--forbidden-zone-cm 200|250|300`, `--floodlit` (outdoors only, never on the beach; an unlit outdoor or beach court closes at 19:00), `--scoreboard` and `--landing-mats` (a match or tournament needs both), `--format seven-a-side|five-a-side|frame-practice` (seven-a-side at least fourteen `--players` on the full court, five-a-side at least ten on the reduced court, frame practice at one frame and never competitive), `--purpose match|practice|coaching|tournament` (coaching and advanced play name their `--coach`, a match names its `--referee`, a tournament a distinct `--second-referee` and is not beginner play), `--division mixed|junior|masters` (the junior division declares a youngest player aged 6 to 17, masters from 35), `--periods` and `--period-minutes 10|12|15` (a match or tournament is three periods, seven-a-side competitive periods fifteen minutes, five-a-side and under-twelve periods at most twelve, `--extra-time-minutes 0|5` tournament only, and the window holds the game clock plus breaks), `--max-passes` (a competitive game allows the three passes of the laws), `--youngest-age` and `--ball-size size-0|size-1|size-2` (nobody under six, under-nines the size-0 ball over the 200 cm zone, under-twelves the size-1 ball under a named coach over the 250 cm zone, from twelve the size-2 ball, a competitive senior game over the 300 cm zone), `--wind-knots` (outdoors or beach only, at most 20; beach play is barefoot), ball/bib/knee-pad/shoe gates (a match keeps at least two balls in play) and hire lines, held deposits.
- `floorball add-rink|rinks|show-rink|rink-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive floorball rink hire (max 4 hours); `--kind full|small|training` held to `--capacity`, `--length-cm`, `--width-cm` and `--goals` (full 3600–4400 by 1800–2200 with two goals, small 2400–3000 by 1200–1500 with two, training 1600–2200 by 800–1100 with one or two), `--surface synthetic|parquet|sport-court` (parquet never on the training rink), `--ceiling-cm` (500–1500 indoors), `--board-height-cm` (the 50 cm boards), `--scoreboard` and `--penalty-benches` (a match or tournament needs both), `--format six-a-side|three-a-side|skills-practice` (six-a-side at least twelve `--players` on the full rink, three-a-side at least six on the small rink, skills practice at one goal and never competitive), `--purpose match|practice|coaching|tournament` (coaching and advanced play name their `--coach`, a match names its `--referee`, a tournament a distinct `--second-referee` and is not beginner play), `--division men|women|mixed|junior|masters` (the junior division declares a youngest player aged 6 to 17, masters play from thirty-five), `--periods` and `--period-minutes 10|15|20` (a match or tournament is three periods, six-a-side periods twenty minutes, three-a-side and under-twelve periods at most fifteen, `--extra-time-minutes 0|5|10` and `--penalty-shootout` tournament only with the shootout after extra time, and the window holds the game clock plus breaks), `--ball-type standard|soft` held to `--youngest-age` (nobody under six, under-twelves on the soft ball under a named coach, every under-eighteen player in protective eyewear), ball/stick/bib/goalkeeper-kit/eyewear gates (a match keeps at least two balls in play, kits both goalkeepers, and the goalkeepers carry no stick) and hire lines, held deposits.
- `rink-hockey add-rink|rinks|show-rink|rink-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive rink hockey rink hire (max 4 hours); `--kind indoor|outdoor` and `--rink-size championship|standard|training` held to `--capacity`, `--length-cm`, `--width-cm` and `--goals` (championship 4000–4400 by 2000–2200 with two goals, standard 3400–3900 by 1700–1900 with two, training 2000–3000 by 1000–1500 with one or two), `--surface parquet|sport-court|polished-concrete|asphalt` (parquet indoors only, asphalt outdoors only, a championship rink parquet or sport-court), `--ceiling-cm` (indoor 500–1200, otherwise none), `--floodlit` (outdoors only; an unlit outdoor rink closes at 19:00), `--scoreboard`, `--boards` (a championship or standard rink is boarded all round; a match or tournament needs a scoreboard inside boards) and `--penalty-box` (timed off a scoreboard; a tournament needs one), `--format five-a-side|four-a-side|three-a-side|goalkeeper-practice` (five-a-side at least ten `--players` on a championship or standard rink, four-a-side at least eight on a standard or training rink, three-a-side at least six on the training rink, goalkeeper practice at one goal and never competitive), `--purpose match|practice|coaching|tournament` (coaching and advanced play name their `--coach`, a match names its `--referee`, a tournament a distinct `--second-referee` and is not beginner play), `--division men|women|mixed|junior|masters` (the junior division declares a youngest player aged 6 to 17, masters play from thirty-five), `--halves` and `--half-minutes 15|20|25` (a match or tournament is two halves, a men's five-a-side competitive half is twenty-five, a women's competitive and four-a-side half at most twenty, three-a-side, goalkeeper-practice and under-twelve halves at most fifteen, `--extra-time-minutes 0|5|10` tournament only with `--penalty-shootout` after extra time, and the window holds the game clock plus breaks), `--youngest-age` (nobody under six, under-twelves under a named coach, every under-eighteen player helmeted), `--wind-knots` (outdoors only, at most 25), every competitive player carries a stick and wears skates, ball/stick/skate/helmet/glove/goalkeeper-kit gates (a match keeps at least two balls in play and kits both goalkeepers) and hire lines, held deposits.
- `bandy add-rink|rinks|show-rink|rink-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive bandy rink hire (max 5 hours); `--kind outdoor|indoor|rink` held to `--capacity`, `--length-cm`, `--width-cm` and `--goals` (outdoor 9500–11000 by 6000–6500 with two goals, indoor 7500–9400 by 4500–5900 with two, rink 4000–6500 by 2500–4400 with one or two and `--boards` all round), `--surface natural-ice|artificial-ice|synthetic-ice` (natural ice outdoors, synthetic never on the full outdoor sheet), `--ceiling-cm` (indoor 600–1500, otherwise none), `--floodlit` (outdoors only; an unlit outdoor or rink sheet closes at 19:00), `--scoreboard`, `--goal-nets` and `--resurfacer` (a match or tournament needs all three and declares `--ice-resurfaced`), `--penalty-boxes` (a `--sin-bin` is served in one), `--format eleven-a-side|seven-a-side|rink-bandy|skills-practice` (eleven-a-side at least twenty-two `--players` and seven-a-side at least fourteen on the outdoor or indoor ice, rink bandy twelve to sixteen on the small boarded sheet, skills practice at one or two goals and never competitive), `--purpose match|practice|coaching|tournament` (coaching and advanced play name their `--coach`, a match names its `--referee`, a tournament a distinct `--linesman` and is not beginner play), `--division men|women|mixed|junior` (the junior division declares a youngest player aged 8 to 17), `--halves` and `--half-minutes 20|25|30|35|40|45` (a match or tournament is two halves, eleven-a-side competitive halves at least forty, a women's competitive half at most forty, seven-a-side, rink-bandy and junior halves at most thirty, under-fourteen halves at most twenty-five, `--extra-time-minutes 0|10|20` tournament only with `--penalty-strokes` after extra time, and the window holds the game clock plus breaks), `--youngest-age` (nobody under eight, under-fourteens under a named coach, every under-eighteen player helmeted), `--wind-knots` (outdoors only, at most 25), every competitive player helmeted and every outfield player with a stick while the goalkeepers play without one, ball/stick/helmet/bib/skate/goalkeeper-kit gates (a match keeps at least two balls in play and kits both goalkeepers) and hire lines, held deposits.
- `golf-sim add-bay|bays|show-bay|bay-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive indoor golf simulator bay hire (max 5 hours); `--kind standard|premium|tour` held to its `--screen-width-cm` (250–400 / 350–550 / 450–700), `--launch-monitors` (tour two, standard one), `--auto-tee` (premium and tour) and `--putting-green` (tour only), `--format stroke-play|match-play|scramble|best-ball` (team formats need two `--golfers`, match play two or four), `--purpose round|practice|coaching|competition` (coaching names its `--coach`; rounds and competitions declare `--holes 9|18` and a `--slope-rating`, practice neither), `--tee championship|regular|forward` (beginners off the championship tee and slopes over 125), `--left-handed-golfers` held to the left- and right-handed club sets hired, shoe and ball-pack gates and hire lines, held deposits.
- `table-tennis add-hall|halls|show-hall|hall-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive table tennis hall hire (max 4 hours); `--kind indoor|outdoor` with `--tables` (capacity four players per table) and `--floor sprung-wood|synthetic|concrete` (sprung wood and `--air-conditioned` indoors only), `--tables-used` with `--format singles|doubles` exactly two or four `--players` per table, `--purpose match|practice|coaching|tournament` (coaching names its `--coach`, a tournament names its `--umpire`, fields at least two tables and plays plastic balls over a best-of-five or seven), `--scoring games-11|games-21`, `--best-of 3|5|7` (best-of-seven needs 90 minutes), `--level` (advanced sessions name their coach), `--youngest-age` (nobody under six), `--ball-type plastic|celluloid`, `--wind-knots` (outdoors only, at most 12), bat/ball/shoe/robot gates (a robot feeds practice and coaching only) and hire lines, held deposits.
- `coworking add-zone|zones|show-zone|zone-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive coworking desk zone hire (max 12 hours); `--kind open|focus|team` with `--desks`, `--monitors`, `--phone-booths` and `--lockers`, `--purpose solo|team|calls` (team work in team zones with at least two workers, calls reserve a booth), desk/monitor/booth/locker gates, monitor and locker hire lines, held deposits.
- `cinema add-room|rooms|show-room|room-status|reprice|schedule|screenings|show-screening|book|bookings|show-booking|admit|cancel-booking|start|complete|cancel-screening|invoice|report` — film screenings with seat bookings at a snapshotted ticket price; accessible seats counted against the room's step-free subset, named bookings invoice once, walk-ups pay at the door.
- `observatory add-deck|decks|show-deck|deck-status|book|list|show|cancel|complete|return-deposit|forfeit-deposit|invoice|report` — exclusive deck hire (max 6 hours) with telescope reservations, an optional per-started-hour guide line, and held deposits.
