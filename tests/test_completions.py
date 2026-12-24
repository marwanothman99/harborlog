"""Shell completions are generated from the parser, never hand-kept."""

import argparse
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from harborlog.cli import build_parser, main
from harborlog.completions import SHELLS, generate


def _leaves(parser: argparse.ArgumentParser, prefix: tuple[str, ...] = ()) -> set[tuple[str, ...]]:
    found: set[tuple[str, ...]] = set()
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for name, sub in action.choices.items():
                found.update(_leaves(sub, (*prefix, name)))
    if not found:
        found.add(prefix)
    return found


@pytest.mark.parametrize("shell", SHELLS)
def test_every_leaf_and_known_flags_are_present(shell: str) -> None:
    script = generate(build_parser(), shell)
    for leaf in _leaves(build_parser()):
        if shell == "fish":
            assert f"-a {leaf[-1]}" in script, leaf
            if len(leaf) == 2:
                assert f"__fish_seen_subcommand_from {leaf[0]}" in script, leaf
        else:
            assert f"'{' '.join(leaf)}|" in script, leaf
    # Global flags, a leaf flag, a late-alphabet command, and choices.
    # Fish spells long flags as `-l name`; bash/zsh use `--name`.
    flags = ("actor-token", "error-log", "customer-id")
    for flag in flags:
        assert (f"-l {flag}" if shell == "fish" else f"--{flag}") in script
    for token in ("parasail", "boat-show"):
        assert token in script
    for choice in ("bash", "zsh", "fish", "individual", "company"):
        assert choice in script


def test_shell_specific_headers() -> None:
    parser = build_parser()
    assert "complete -F _harborlog harborlog" in generate(parser, "bash")
    assert generate(parser, "zsh").startswith("#compdef harborlog")
    assert "complete -c harborlog -f" in generate(parser, "fish")
    assert "__fish_use_subcommand' -a customer" in generate(parser, "fish")
    assert "-l customer-id -r" in generate(parser, "fish")


def test_generation_is_deterministic_and_rejects_unknown_shells() -> None:
    parser = build_parser()
    for shell in SHELLS:
        assert generate(parser, shell) == generate(build_parser(), shell)
    with pytest.raises(ValueError, match="unknown shell"):
        generate(parser, "powershell")


def test_command_needs_no_database(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "missing.db"
    assert main(["--db", str(db), "completions", "bash"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("# Bash completion for harborlog")
    assert "complete -F _harborlog harborlog" in out
    assert not db.exists()


def test_command_json_payload(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "missing.db"
    assert main(["--db", str(db), "--json", "completions", "fish"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["shell"] == "fish"
    assert "complete -c harborlog" in payload["script"]
    assert not db.exists()


def test_unknown_shell_is_unusable_input(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["completions", "powershell"])
    assert excinfo.value.code == 2
    capsys.readouterr()


@pytest.mark.parametrize("shell", ["bash", "zsh"])
def test_generated_script_parses_in_its_shell(shell: str) -> None:
    executable = shutil.which(shell)
    if executable is None:
        pytest.skip(f"{shell} not installed")
    script = generate(build_parser(), shell)
    result = subprocess.run(
        [executable, "-n"], input=script, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
