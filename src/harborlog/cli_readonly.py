"""Read-only command classification for the CLI entry point.

Read-only commands open SQLite with ``mode=ro``: they never create,
migrate, or write the database, and a missing database is a typed
``db_not_found`` exit 2. Classification is deliberately fail-closed:
an unlisted command/action is a write. The tables below are the whole
policy; ``tests/test_readonly.py`` ties every entry to a real parser
leaf and pins the collision cases (``status`` is a write for hire
fleets but a read for fuel/waste; venue ``report`` is a read).
"""

from __future__ import annotations

READ_ONLY_COMMANDS = frozenset("doctor health metrics export report audit".split())

READ_ONLY_ACTIONS = frozenset(
    "list show queue sla recurring matches availability tank-list space-list "
    "staff-list shift-list venue-list areas show-area rooms show-room studios "
    "show-studio catering-items show-catering-item catering-lines show-equipment "
    "rentals bookings entries results candidates moves expiring expired compliance "
    "assignments slot-list listings offers visits due containers deposits collections "
    "issues overdue boats events actions readiness tiers discount lines open spots "
    "zones permits occupancy summary latest payments preference redemptions account "
    "accounts daily gale-days equipment plans jobs routes checks products batches "
    "low-stock sales machines cycles on next range expenses actual overspent yearly "
    "book-value logs monthly alerts checkouts trips tickets check-voucher items "
    "warranty packages rates open-charges award hires catches check-permit departures "
    "stands slots stays weekly payroll statement insurance export-customers "
    "export-berths check quote lifts show-lift inspections defects work-jobs "
    "show-booking weather-check bays show-bay decks show-deck show-boat show-trip "
    "lanes show-lane courts show-court motors show-motor readings show-rental units "
    "show-unit screenings show-screening care-logs arrays show-array sessions "
    "show-session show-zone tubs show-tub walls show-wall rings show-ring halls "
    "show-hall ranges show-range pitches show-pitch diamonds show-diamond fields "
    "show-field grounds show-ground ovals show-oval rinks show-rink sheets show-sheet".split()
)

REPORT_COMMANDS = frozenset(
    "event pass yard locker service mooring credit winter trailer regatta deposit "
    "dunning ramp gym clubhouse ice-bait buoy helipad observatory pool court bowling "
    "arcade library yoga coworking karaoke hot-tub recording water-taxi outboard "
    "bait-freezer pressure-wash solar-clean cinema kennel battery-locker pilates "
    "escape-room climbing squash dance photo-studio massage spinning martial-arts "
    "boxing rowing fencing archery badminton basketball golf-sim table-tennis "
    "volleyball dodgeball pickleball handball futsal lacrosse rugby softball "
    "field-hockey cricket baseball gaelic-football netball australian-football "
    "hurling korfball shinty bandy tchoukball floorball rink-hockey roller-hockey "
    "ice-hockey broomball ringette sledge-hockey ice-stock curling speed-skating "
    "short-track ice-dance synchronized-skating figure-skating bobsleigh luge "
    "skeleton ski-jumping".split()
)

# Commands whose ``status`` leaf only reports state; everywhere else
# ``status`` sets state and is a write.
STATUS_READ_COMMANDS = frozenset({"fuel", "waste"})


def is_read_only(command: str, action: str) -> bool:
    """Whether ``command action`` may run against a read-only database."""
    return (
        command in READ_ONLY_COMMANDS
        or action in READ_ONLY_ACTIONS
        or (command in STATUS_READ_COMMANDS and action in {"status", "report"})
        or (command in REPORT_COMMANDS and action in {"report", "list"})
    )
