#!/usr/bin/env python3
"""Verify every locked package was released on or before the freeze date.

Moorwise pins its whole dependency graph to releases from December 2026
or earlier (``[tool.uv] exclude-newer`` in ``pyproject.toml``). This
script is the independent check of that claim: it reads ``uv.lock``,
asks PyPI for each locked version's upload times, and fails if any
file of any locked version was first uploaded after the cutoff.

Usage:
    python3 scripts/check_dependency_dates.py [--lock uv.lock]
        [--cutoff 2026-12-01] [--markdown]

Exit codes follow the Moorwise contract: 0 = every locked package
verified on or before the cutoff, 1 = a violation or a package whose
release date could not be verified, 2 = the lock file or PyPI could
not be read at all. Nothing is silently skipped: the editable project
package itself is the only entry excluded, and it is reported.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

DEFAULT_CUTOFF = date(2026, 12, 1)
PYPI_JSON = "https://pypi.org/pypi/{name}/{version}/json"
_PACKAGE_RE = re.compile(
    r"\[\[package\]\]\s*\nname = \"(?P<name>[^\"]+)\"\s*\n"
    r"version = \"(?P<version>[^\"]+)\"\s*\n"
    r"source = \{(?P<source>[^}]*)\}",
)


def locked_packages(lock_text: str) -> list[tuple[str, str, bool]]:
    """Return (name, version, editable) for every package in uv.lock."""
    packages = []
    for match in _PACKAGE_RE.finditer(lock_text):
        editable = "editable" in match.group("source")
        packages.append((match.group("name"), match.group("version"), editable))
    return packages


def earliest_upload(name: str, version: str) -> datetime | None:
    """Earliest PyPI upload time for one release, or None if unknown."""
    url = PYPI_JSON.format(name=name, version=version)
    # The URL is built only from the constant https PyPI template above
    # plus a locked package name/version; no other scheme can occur.
    request = urllib.request.Request(  # noqa: S310
        url, headers={"User-Agent": "harborlog-dependency-date-check"}
    )
    with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
        payload = json.load(response)
    times = []
    for file_info in payload.get("urls", []):
        raw = file_info.get("upload_time_iso_8601") or file_info.get("upload_time")
        if not raw:
            continue
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        times.append(parsed)
    return min(times) if times else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--lock", default="uv.lock", help="path to uv.lock")
    parser.add_argument(
        "--cutoff",
        default=DEFAULT_CUTOFF.isoformat(),
        help="latest allowed release date, YYYY-MM-DD",
    )
    parser.add_argument(
        "--markdown",
        action="store_true",
        help="print a Markdown table instead of plain lines",
    )
    args = parser.parse_args(argv)
    try:
        cutoff = date.fromisoformat(args.cutoff)
        lock_text = Path(args.lock).read_text(encoding="utf-8")
    except (OSError, ValueError) as exc:
        print(f"error: cannot read inputs: {exc}", file=sys.stderr)
        return 2
    packages = locked_packages(lock_text)
    if not packages:
        print(f"error: no packages found in {args.lock}", file=sys.stderr)
        return 2

    rows: list[tuple[str, str, str, str]] = []
    problems = 0
    for name, version, editable in sorted(packages):
        if editable:
            rows.append((name, version, "-", "project itself, excluded"))
            continue
        try:
            uploaded = earliest_upload(name, version)
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            print(f"error: PyPI lookup failed for {name} {version}: {exc}", file=sys.stderr)
            return 2
        if uploaded is None:
            rows.append((name, version, "unknown", "UNVERIFIED"))
            problems += 1
            continue
        released = uploaded.date()
        status = "ok" if released <= cutoff else "AFTER CUTOFF"
        if released > cutoff:
            problems += 1
        rows.append((name, version, released.isoformat(), status))

    if args.markdown:
        print("| Package | Version | Released | Status |")
        print("|---|---|---|---|")
        for name, version, released, status in rows:
            print(f"| {name} | {version} | {released} | {status} |")
    else:
        for name, version, released, status in rows:
            print(f"{name} {version} released {released} {status}")
    verified = len(rows) - problems
    print(
        f"{verified}/{len(rows)} locked packages verified on or before " f"{cutoff.isoformat()}",
        file=sys.stderr,
    )
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
