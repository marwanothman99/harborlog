# Contributing

## Setup

```bash
uv sync --locked
uv run pytest
```

## Rules that keep the codebase honest

- Money is integer USD cents. Dates are ISO. Reservation intervals are
  `[start, end)`.
- Invalid input fails loudly with a typed error and a stable code; never
  clamp, default, or silently skip.
- Exit codes: `0` answered, `1` negative/partial answer, `2` unusable input.
- One transaction boundary per multi-row write; check-then-write rules
  re-read inside the lock.
- Tests assert exact outcomes (values, error codes, exit codes), not shapes.
- Dependencies stay on their pre-2025 release lines (see `SECURITY.md`).
- Modules stay under roughly 300 lines; split at real seams.

## Before committing

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run coverage run -m pytest && uv run coverage report
uv run python scripts/duplication.py --max-duplicate-percent 34.85
```

The coverage report enforces a 98% branch-coverage floor
(`fail_under` in `pyproject.toml`), measured on the full suite; CI runs
the same gate on Python 3.10/3.11/3.12 across Linux, macOS, and Windows.
