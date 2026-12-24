# Dependencies

Moorwise has **no runtime dependencies**: `dependencies = []` in
`pyproject.toml`, and the shipped CLI uses only the Python standard
library (Python 3.10+). Everything below is development tooling.

## The December 2026 freeze

Every direct and transitive development dependency is pinned to a
release from **December 2026 or earlier**. The cap is enforced at
resolution time by uv:

```toml
[tool.uv]
exclude-newer = "2026-12-01T23:59:59Z"
```

`uv.lock` is committed and CI installs with `uv sync --locked`, so the
graph cannot drift. Dependabot is configured to ignore versions past
the caps. The freeze is a deliberate reproducibility choice;
`pip-audit --strict` runs in CI against exported dev requirements so
any advisory against the locked graph is reported rather than silently
absorbed.

Direct development dependencies (bounded ranges in `pyproject.toml`):
pytest, coverage, ruff, mypy, pip-audit. The build backend is
hatchling `>=1.25,<1.26` (build-time only, not in `uv.lock`).

## Verifying the freeze

`scripts/check_dependency_dates.py` independently checks the claim
against PyPI: for every package in `uv.lock` it fetches the locked
version's upload times and fails if the earliest upload is after
2026-12-01 (exit 1), or if PyPI/the lock cannot be read (exit 2).
The editable `harborlog` entry itself is the only exclusion.

```bash
python3 scripts/check_dependency_dates.py
python3 scripts/check_dependency_dates.py --markdown
```

## Locked packages and release dates

Verified against `uv.lock` on 2026-12-24: all locked third-party
packages were released on or before 2026-12-01. The direct dev tools
are pytest 9.2.0, mypy 1.14.1, coverage 7.6.12, ruff 0.8.6 and
pip-audit 2.7.3.

| Package | Version | Status |
|---|---|---|
| boolean-py | 5.0 | ok |
| cachecontrol | 0.15.0 | ok |
| certifi | 2026.11.20 | ok |
| charset-normalizer | 3.5.3 | ok |
| colorama | 0.4.6 | ok |
| coverage | 7.6.12 | ok |
| cyclonedx-python-lib | 7.6.2 | ok |
| defusedxml | 0.7.1 | ok |
| exceptiongroup | 1.3.2 | ok |
| filelock | 4.3.2 | ok |
| html5lib | 1.1 | ok |
| idna | 3.20 | ok |
| iniconfig | 2.3.1 | ok |
| license-expression | 30.4.4 | ok |
| markdown-it-py | 4.3.0 | ok |
| mdurl | 0.1.2 | ok |
| harborlog | 0.82.0 | project itself, excluded |
| msgpack | 1.2.4 | ok |
| mypy | 1.14.1 | ok |
| mypy-extensions | 1.2.0 | ok |
| packageurl-python | 0.17.6 | ok |
| packaging | 26.4 | ok |
| pip | 26.3 | ok |
| pip-api | 0.0.35 | ok |
| pip-audit | 2.7.3 | ok |
| pip-requirements-parser | 32.0.1 | ok |
| pluggy | 1.7.0 | ok |
| py-serializable | 1.1.2 | ok |
| pygments | 2.21.0 | ok |
| pyparsing | 3.3.3 | ok |
| pytest | 9.2.0 | ok |
| requests | 2.34.2 | ok |
| rich | 15.0.0 | ok |
| ruff | 0.8.6 | ok |
| six | 1.17.0 | ok |
| sortedcontainers | 2.4.0 | ok |
| toml | 0.10.2 | ok |
| tomli | 2.5.0 | ok |
| typing-extensions | 4.16.0 | ok |
| urllib3 | 2.8.0 | ok |
| webencodings | 0.6.1 | ok |
