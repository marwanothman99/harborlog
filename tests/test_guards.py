"""Guard tests: docs, parser, examples, listing limits, and source hygiene.

These pin the surfaces that drift silently as commands are added:

- every leaf command in the parser is documented in docs/commands.md and
  every documented leaf exists (per-leaf flags are not enumerated in the
  docs; ``--help`` is their reference, so flags are guarded the other way:
  every flag the docs mention must exist, and every global flag must be
  documented);
- every runnable ``harborlog`` example block in README.md and docs/*.md
  actually runs, in order, against a fresh database;
- docs/man/harborlog.1 lists every leaf command and is byte-identical
  to the page ``harborlog man`` generates from the parser;
- every list command caps at 500 rows by default and accepts
  ``--limit`` to lift or lower the cap, as docs/commands.md states;
- src/ has no function-local imports and no TODO/FIXME markers.
"""

import argparse
import ast
import json
import re
import shlex
import sqlite3
from pathlib import Path

import pytest

from harborlog import manpage
from harborlog.cli import build_parser, main
from harborlog.registry import create_customer, list_customers
from harborlog.store import connect
from tests.conftest import ACTOR

ROOT = Path(__file__).resolve().parent.parent
DOC_FILES = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]

# Flags in the docs that belong to other tools (uv, docker, ruff,
# scripts/check_dependency_dates.py), not to
# the harborlog parser. Each must still appear in the docs, so this list
# cannot rot into a blanket exemption.
EXTERNAL_FLAGS = {"--locked", "--rm", "--check", "--markdown", "--strict"}


def _leaves(
    parser: argparse.ArgumentParser, prefix: tuple[str, ...] = ()
) -> dict[tuple[str, ...], argparse.ArgumentParser]:
    found: dict[tuple[str, ...], argparse.ArgumentParser] = {}
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for name, sub in action.choices.items():
                found.update(_leaves(sub, (*prefix, name)))
    if not found:
        found[prefix] = parser
    return found


def _top_level_commands(parser: argparse.ArgumentParser) -> set[str]:
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return set(action.choices)
    return set()


def _documented_leaves() -> set[tuple[str, ...]]:
    parser = build_parser()
    top_level = _top_level_commands(parser)
    documented: set[tuple[str, ...]] = set()
    for path in DOC_FILES:
        text = path.read_text(encoding="utf-8")
        # A bullet whose first span is a command must name a real group,
        # so a renamed group cannot slip past the span filter below.
        if path.name == "commands.md":
            for bullet in re.finditer(r"^- `([^`]+)`", text, flags=re.MULTILINE):
                first = bullet.group(1).split()[0]
                assert first in top_level, f"{path.name}: unknown group {first!r}"
                if len(bullet.group(1).split()) == 1:
                    documented.add((first,))
        for span in re.findall(r"`([^`]+)`", text):
            tokens = span.split()
            if not tokens or tokens[0] not in top_level:
                continue
            if len(tokens) == 1:
                continue  # prose span; 1-level leaves come from bullets below
            if not re.fullmatch(r"[a-z][a-z0-9|-]*", tokens[1]):
                documented.add((tokens[0],))
            else:
                for action in tokens[1].split("|"):
                    documented.add((tokens[0], action))
    return documented


def test_every_leaf_command_is_documented_and_vice_versa() -> None:
    parser_leaves = set(_leaves(build_parser()))
    documented = _documented_leaves()
    assert documented - parser_leaves == set(), "documented but not in parser"
    assert parser_leaves - documented == set(), "in parser but not documented"


def test_man_page_lists_every_leaf_and_matches_generated_page() -> None:
    page = (ROOT / "docs" / "man" / "harborlog.1").read_text(encoding="utf-8")
    for leaf in sorted(_leaves(build_parser())):
        heading = f"\\fBharborlog {' '.join(leaf)}\\fR"
        assert heading in page, f"man page missing leaf {' '.join(leaf)}"
    assert page == manpage.generate(build_parser()), (
        "docs/man/harborlog.1 drifted from the parser; regenerate with "
        "`harborlog man > docs/man/harborlog.1`"
    )


def test_documented_flags_exist_and_global_flags_are_documented() -> None:
    parser = build_parser()
    parser_flags = {
        option
        for leaf in _leaves(parser).values()
        for action in leaf._actions
        for option in action.option_strings
    }
    global_flags = {option for action in parser._actions for option in action.option_strings}
    docs = "\n".join(path.read_text(encoding="utf-8") for path in DOC_FILES)
    documented_flags = set(re.findall(r"--[a-z][a-z0-9-]*", docs))
    assert documented_flags - parser_flags - global_flags == EXTERNAL_FLAGS
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for flag in sorted(global_flags - {"-h", "--help"}):
        assert flag in readme, f"global flag {flag} not documented in README"


def _bash_blocks(path: Path) -> list[list[str]]:
    blocks: list[list[str]] = []
    current: list[str] | None = None
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("```"):
            if current is None and line.strip() == "```bash":
                current = []
            elif current is not None:
                blocks.append([entry for entry in current if entry.strip()])
                current = None
        elif current is not None:
            current.append(line)
    return blocks


@pytest.mark.parametrize("path", DOC_FILES, ids=lambda path: path.name)
def test_runnable_doc_examples_execute(
    path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Bash blocks made only of harborlog commands run verbatim, in order.

    Blocks for other tools (uv, docker, environment assignments) are
    skipped, but a block that mentions harborlog without being runnable
    must be one of the known install/container forms, so a new example
    cannot silently go unexecuted.
    """
    monkeypatch.chdir(tmp_path)
    (tmp_path / "backups").mkdir()
    # The runbook operates on an existing marina.db; the README quick
    # start creates its own, so only pre-create where no init is shown.
    blocks = _bash_blocks(path)

    def is_harborlog(line: str) -> bool:
        # A line may carry leading MOORWISE_* environment assignments,
        # as the encrypted-backup example does for its passphrase.
        tokens = shlex.split(line)
        while tokens and re.fullmatch(r"MOORWISE_[A-Z_]+=.*", tokens[0]):
            tokens = tokens[1:]
        return bool(tokens) and tokens[0] == "harborlog"

    runnable = [block for block in blocks if block and all(is_harborlog(line) for line in block)]
    for block in blocks:
        if block in runnable or not any("harborlog" in line for line in block):
            continue
        assert all(
            line.startswith(("uv ", "docker ", "#")) for line in block
        ), f"{path.name}: unexecuted harborlog example block: {block}"
    if runnable and not any(" init" in line for block in runnable for line in block):
        assert main(["--db", "marina.db", "init"]) == 0
    for block in runnable:
        for line in block:
            tokens = shlex.split(line)
            while tokens and re.fullmatch(r"MOORWISE_[A-Z_]+=.*", tokens[0]):
                name, _, value = tokens[0].partition("=")
                monkeypatch.setenv(name, value)
                tokens = tokens[1:]
            argv = tokens[1:]
            # The runbook's fixed /tmp path is redirected into tmp_path.
            argv = [
                str(tmp_path / "restore-check.db")
                if arg == "/tmp/restore-check.db"  # noqa: S108
                else arg
                for arg in argv
            ]
            assert main(argv) == 0, f"{path.name}: example failed: {line}"


def test_listing_caps_at_500_by_default_and_limit_lifts_it(
    conn: sqlite3.Connection, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """docs/commands.md: lists cap at 500 rows; --limit lifts the cap."""
    total = 505
    for index in range(total):
        create_customer(conn, ACTOR, name=f"Customer {index:03d}", email=f"c{index}@example.com")
    assert len(list_customers(conn)) == 500
    assert len(list_customers(conn, limit=total)) == total
    # The same behaviour through the CLI, where --limit is exposed.
    db = tmp_path / "marina.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    cli_conn = connect(str(db))
    for index in range(total):
        create_customer(
            cli_conn, ACTOR, name=f"Customer {index:03d}", email=f"c{index}@example.com"
        )
    cli_conn.close()
    assert main(["--db", str(db), "--json", "customer", "list"]) == 0
    assert len(json.loads(capsys.readouterr().out)) == 500
    assert main(["--db", str(db), "--json", "customer", "list", "--limit", "505"]) == 0
    assert len(json.loads(capsys.readouterr().out)) == total


def test_every_list_leaf_accepts_limit(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """docs/commands.md: every list command accepts --limit (default 500).

    A list leaf is one whose help starts with "list " (``brokerage
    list-vessel`` is a write, "list a vessel for sale", and excluded).
    """
    missing: list[str] = []
    checked = 0

    def walk(parser: argparse.ArgumentParser, prefix: tuple[str, ...]) -> None:
        nonlocal checked
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction):
                helps = {choice.dest: choice.help or "" for choice in action._choices_actions}
                for name, sub in action.choices.items():
                    help_text = helps.get(name, "")
                    if help_text.startswith("list ") and not help_text.startswith("list a "):
                        checked += 1
                        limits = [opt for opt in sub._actions if "--limit" in opt.option_strings]
                        if not limits or limits[0].default != 500:
                            missing.append(" ".join((*prefix, name)))
                    walk(sub, (*prefix, name))

    walk(build_parser(), ())
    assert checked >= 130
    assert missing == []
    # The flag reaches the domain and is validated there: a limit
    # below 1 is exit 2, never SQLite's "negative means unlimited".
    db = tmp_path / "marina.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "--json", "fuel", "tank-list", "--limit", "1"]) == 0
    assert json.loads(capsys.readouterr().out) == []
    assert main(["--db", str(db), "fuel", "tank-list", "--limit", "0"]) == 2
    assert main(["--db", str(db), "locker", "list", "--limit", "-1"]) == 2
    assert main(["--db", str(db), "engine", "list", "--limit", "0"]) == 2


def test_source_has_no_local_imports_or_markers() -> None:
    offenders: list[str] = []
    for path in sorted((ROOT / "src" / "harborlog").glob("*.py")):
        text = path.read_text(encoding="utf-8")
        for marker in ("TODO", "FIXME"):
            if marker in text:
                offenders.append(f"{path.name}: contains {marker}")
        tree = ast.parse(text, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                for inner in ast.walk(node):
                    if isinstance(inner, ast.Import | ast.ImportFrom):
                        offenders.append(f"{path.name}:{inner.lineno}: import inside {node.name}")
    assert offenders == []


def test_lockfile_version_matches_package_version() -> None:
    # uv.lock records the editable harborlog package version; when it
    # drifts from pyproject.toml, `uv sync --locked` (CI, Dockerfile,
    # release) refuses to install at all. Pin the two together so a
    # release bump that forgets `uv lock` fails here instead.
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    declared = re.search(r'^version = "([^"]+)"', pyproject, flags=re.MULTILINE)
    assert declared is not None
    lock = (ROOT / "uv.lock").read_text(encoding="utf-8")
    locked = re.search(r'\[\[package\]\]\nname = "harborlog"\nversion = "([^"]+)"', lock)
    assert locked is not None
    assert locked.group(1) == declared.group(1)
