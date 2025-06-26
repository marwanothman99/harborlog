"""CLI handlers: solar panel cleaning."""

from __future__ import annotations

from moorwise import solar
from moorwise.handlers_common import route

ROUTES = {
    ("solar-clean", "add-array"): route(
        solar.create_array,
        "@actor",
        same=(
            "code name location mounting panel_count capacity_watts "
            "tilt_degrees clean_cents_per_panel setup_cents"
        ),
        customer_id="customer",
        vessel_id="vessel",
    ),
    ("solar-clean", "arrays"): route(solar.list_arrays, limit="limit"),
    ("solar-clean", "show-array"): route(solar.get_array, "id"),
    ("solar-clean", "array-status"): route(solar.set_array_status, "@actor", "id", status="status"),
    ("solar-clean", "reprice"): route(
        solar.reprice_array, "@actor", "id", same="clean_cents_per_panel setup_cents"
    ),
    ("solar-clean", "quote"): route(solar.quote_job, same="panels method", array_id="array"),
    ("solar-clean", "book"): route(
        solar.book_job,
        "@actor",
        same="method panels",
        array_id="array",
        customer_id="customer",
        starts_at="starts",
        ends_at="ends",
    ),
    ("solar-clean", "list"): route(solar.list_jobs, limit="limit"),
    ("solar-clean", "show"): route(solar.get_job, "id"),
    ("solar-clean", "start"): route(solar.start_job, "@actor", "id"),
    ("solar-clean", "complete"): route(
        solar.complete_job,
        "@actor",
        "id",
        same="panels_cleaned water_litres output_before_watts output_after_watts",
    ),
    ("solar-clean", "cancel"): route(solar.cancel_job, "@actor", "id"),
    ("solar-clean", "invoice"): route(solar.invoice_job, "@actor", job_id="id", due_date="due"),
    ("solar-clean", "overdue"): route(solar.overdue_jobs),
    ("solar-clean", "report"): route(solar.solar_report),
}
