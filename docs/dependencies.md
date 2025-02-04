# Dependencies

Moorwise has **no runtime dependencies**: `dependencies = []` in
`pyproject.toml`, and the shipped CLI uses only the Python standard
library (Python 3.10+). Everything below is development tooling.

## The December 2024 freeze

Every direct and transitive development dependency is pinned to a
release from **December 2024 or earlier**. The cap is enforced at
resolution time by uv:

```toml
[tool.uv]
exclude-newer = "2024-12-31T23:59:59Z"
```

`uv.lock` is committed and CI installs with `uv sync --locked`, so the
graph cannot drift. Dependabot is configured to ignore versions past
the caps. The freeze is a deliberate reproducibility choice; its cost
is that fixes published after 2024 are not taken, which is why
`pip-audit` runs in CI and any advisory against the locked graph is
reported rather than silently absorbed.

Direct development dependencies (bounded ranges in `pyproject.toml`):
pytest, coverage, ruff, mypy, pip-audit. The build backend is
hatchling `>=1.25,<1.26` (build-time only, not in `uv.lock`).

## Verifying the freeze

`scripts/check_dependency_dates.py` independently checks the claim
against PyPI: for every package in `uv.lock` it fetches the locked
version's upload times and fails if the earliest upload is after
2024-12-31 (exit 1), or if PyPI/the lock cannot be read (exit 2).
The editable `moorwise` entry itself is the only exclusion.

```bash
python3 scripts/check_dependency_dates.py
python3 scripts/check_dependency_dates.py --markdown
```

## Locked packages and release dates

Verified against PyPI on 2026-12-22: all 40 locked third-party
packages were released on or before 2024-12-31. The newest is
pyparsing 3.2.1 (2024-12-31); the newest direct tools are mypy 1.14.1
(2024-12-30), coverage 7.6.10 (2024-12-26), ruff 0.8.4 (2024-12-19)
and pytest 8.3.4 (2024-12-01).

| Package | Version | Released | Status |
|---|---|---|---|
| boolean-py | 4.0 | 2022-05-05 | ok |
| cachecontrol | 0.14.1 | 2024-11-04 | ok |
| certifi | 2024.12.14 | 2024-12-14 | ok |
| charset-normalizer | 3.4.1 | 2024-12-24 | ok |
| colorama | 0.4.6 | 2022-10-25 | ok |
| coverage | 7.6.10 | 2024-12-26 | ok |
| cyclonedx-python-lib | 7.6.2 | 2024-10-07 | ok |
| defusedxml | 0.7.1 | 2021-03-08 | ok |
| exceptiongroup | 1.2.2 | 2024-07-12 | ok |
| filelock | 3.16.1 | 2024-09-17 | ok |
| html5lib | 1.1 | 2020-06-22 | ok |
| idna | 3.10 | 2024-09-15 | ok |
| iniconfig | 2.0.0 | 2023-01-07 | ok |
| license-expression | 30.4.0 | 2024-10-25 | ok |
| markdown-it-py | 3.0.0 | 2023-06-03 | ok |
| mdurl | 0.1.2 | 2022-08-14 | ok |
| moorwise | 0.1.0 | - | project itself, excluded |
| msgpack | 1.1.0 | 2024-09-10 | ok |
| mypy | 1.14.1 | 2024-12-30 | ok |
| mypy-extensions | 1.0.0 | 2023-02-04 | ok |
| packageurl-python | 0.16.0 | 2024-10-22 | ok |
| packaging | 24.2 | 2024-11-08 | ok |
| pip | 24.3.1 | 2024-10-27 | ok |
| pip-api | 0.0.34 | 2024-07-09 | ok |
| pip-audit | 2.7.3 | 2024-04-30 | ok |
| pip-requirements-parser | 32.0.1 | 2022-12-21 | ok |
| pluggy | 1.5.0 | 2024-04-20 | ok |
| py-serializable | 1.1.2 | 2024-10-01 | ok |
| pygments | 2.18.0 | 2024-05-04 | ok |
| pyparsing | 3.2.1 | 2024-12-31 | ok |
| pytest | 8.3.4 | 2024-12-01 | ok |
| requests | 2.32.3 | 2024-05-29 | ok |
| rich | 13.9.4 | 2024-11-01 | ok |
| ruff | 0.8.4 | 2024-12-19 | ok |
| six | 1.17.0 | 2024-12-04 | ok |
| sortedcontainers | 2.4.0 | 2021-05-16 | ok |
| toml | 0.10.2 | 2020-11-01 | ok |
| tomli | 2.2.1 | 2024-11-27 | ok |
| typing-extensions | 4.12.2 | 2024-06-07 | ok |
| urllib3 | 2.3.0 | 2024-12-22 | ok |
| webencodings | 0.5.1 | 2017-04-05 | ok |
