"""Guard tests: the tracked tree contains product content only."""

import subprocess
from pathlib import Path

FORBIDDEN_NAMES = {
    "STATE.md",
    "TODO.md",
    "PLAN.md",
    "NOTES.md",
    "SCRATCH.md",
    ".env",
    "credentials.json",
}
FORBIDDEN_SUFFIXES = (".db", ".log", ".pyc", ".coverage")


def tracked_files() -> list[str]:
    root = Path(__file__).resolve().parent.parent
    result = subprocess.run(
        ["git", "ls-files"], cwd=root, capture_output=True, text=True, check=True
    )
    return result.stdout.splitlines()


def test_no_internal_notes_or_secrets_tracked() -> None:
    offenders = [
        path
        for path in tracked_files()
        if Path(path).name in FORBIDDEN_NAMES
        or path.endswith(FORBIDDEN_SUFFIXES)
        or "__pycache__" in path
        or path.startswith(".venv/")
    ]
    assert offenders == []


def test_gitignore_covers_internal_files() -> None:
    root = Path(__file__).resolve().parent.parent
    ignore = (root / ".gitignore").read_text(encoding="utf-8")
    for pattern in (".env", "__pycache__/", ".venv/", "STATE.md", "*.log"):
        assert pattern in ignore
