#!/usr/bin/env python3
"""Measure duplicated lines and repeated blocks in the Python sources.

Reports exact duplicate non-blank, non-comment lines (raw and filtered of
trivial lines such as imports and closing brackets) and repeated 6-line
blocks. Exits 1 when the filtered duplicate percentage exceeds the ceiling
given with --max-duplicate-percent, so CI can ratchet it down.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

TRIVIAL_PREFIXES = ("import ", "from ", ")", "]", "}", "else:", "try:", "return None")


def source_lines(root: Path) -> list[tuple[Path, int, str]]:
    lines: list[tuple[Path, int, str]] = []
    for path in sorted(root.rglob("*.py")):
        for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            text = raw.strip()
            if text and not text.startswith("#"):
                lines.append((path, number, text))
    return lines


def measure(root: Path) -> dict[str, float]:
    lines = source_lines(root)
    texts = [text for _, _, text in lines]
    counts = Counter(texts)
    duplicate_lines = sum(count - 1 for count in counts.values() if count > 1)
    filtered = [t for t in texts if not t.startswith(TRIVIAL_PREFIXES) and len(t) > 3]
    filtered_counts = Counter(filtered)
    filtered_duplicates = sum(count - 1 for count in filtered_counts.values() if count > 1)
    blocks: Counter[tuple[str, ...]] = Counter()
    per_file: dict[Path, list[str]] = {}
    for path, _, text in lines:
        per_file.setdefault(path, []).append(text)
    for file_lines in per_file.values():
        for index in range(len(file_lines) - 5):
            blocks[tuple(file_lines[index : index + 6])] += 1
    repeated_blocks = sum(count - 1 for count in blocks.values() if count > 1)
    total = len(texts) or 1
    filtered_total = len(filtered) or 1
    return {
        "lines": float(len(texts)),
        "duplicate_percent_raw": duplicate_lines / total * 100,
        "duplicate_percent_filtered": filtered_duplicates / filtered_total * 100,
        "repeated_6_line_blocks": float(repeated_blocks),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default="src")
    parser.add_argument("--max-duplicate-percent", type=float, default=100.0)
    args = parser.parse_args()
    result = measure(Path(args.root))
    print(f"non-blank non-comment lines: {int(result['lines'])}")
    print(f"duplicate lines (raw): {result['duplicate_percent_raw']:.2f}%")
    print(f"duplicate lines (filtered): {result['duplicate_percent_filtered']:.2f}%")
    print(f"repeated 6-line blocks: {int(result['repeated_6_line_blocks'])}")
    if result["duplicate_percent_filtered"] > args.max_duplicate_percent:
        print(
            f"filtered duplication {result['duplicate_percent_filtered']:.2f}% "
            f"exceeds ceiling {args.max_duplicate_percent:.2f}%",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
