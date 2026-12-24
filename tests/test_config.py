"""Config file: parsing, validation, precedence, and CLI integration."""

import json
import sys
from pathlib import Path

import pytest

from harborlog.cli import main
from harborlog.config import (
    FileConfig,
    _parse_flat_toml,
    choose_config_path,
    default_config_path,
    load_config,
)
from harborlog.errors import MoorwiseError


@pytest.fixture(autouse=True)
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """No real config file or MOORWISE_* variable leaks into a test."""
    for name in (
        "MOORWISE_CONFIG",
        "MOORWISE_DB",
        "MOORWISE_ACTOR",
        "MOORWISE_ACTOR_TOKEN",
        "MOORWISE_ERROR_LOG",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))


def _toml_path(p: Path) -> str:
    return str(p).replace("\\", "/") if sys.platform == "win32" else str(p)


def write_config(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "config.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_loads_every_known_key(tmp_path: Path) -> None:
    path = write_config(
        tmp_path,
        "# marina settings\ndb = \"marina.db\"\nactor = 'front-desk'\n"
        'json = true\nlog_format = "json"\nerror_log = "errors.jsonl" # failures\n',
    )
    assert load_config(path, required=True) == FileConfig(
        db="marina.db",
        actor="front-desk",
        json=True,
        log_format="json",
        error_log="errors.jsonl",
    )


def test_missing_default_is_empty_but_named_missing_is_an_error(tmp_path: Path) -> None:
    missing = tmp_path / "nope.toml"
    assert load_config(missing, required=False) == FileConfig()
    with pytest.raises(MoorwiseError) as caught:
        load_config(missing, required=True)
    assert caught.value.code == "config_not_found"
    assert caught.value.exit_status == 2


def test_unknown_key_is_refused_without_echoing_its_value(tmp_path: Path) -> None:
    path = write_config(tmp_path, 'actor_token = "do-not-print-me"\n')
    with pytest.raises(MoorwiseError) as caught:
        load_config(path, required=True)
    assert caught.value.code == "config_unknown_key"
    assert "actor_token" in caught.value.message
    assert "do-not-print-me" not in caught.value.message


@pytest.mark.parametrize(
    "text",
    [
        'json = "yes"\n',
        "db = 123\n",
        'log_format = "xml"\n',
        'actor = "  "\n',
        'db = ""\n',
    ],
)
def test_invalid_values_are_typed_errors(tmp_path: Path, text: str) -> None:
    path = write_config(tmp_path, text)
    with pytest.raises(MoorwiseError) as caught:
        load_config(path, required=True)
    assert caught.value.code == "config_invalid_value"
    assert caught.value.exit_status == 2


def test_malformed_oversized_and_unreadable_configs(tmp_path: Path) -> None:
    malformed = write_config(tmp_path, "db = [\n")
    with pytest.raises(MoorwiseError) as caught:
        load_config(malformed, required=True)
    assert caught.value.code == "config_invalid"

    oversized = write_config(tmp_path, "# " + "x" * (64 * 1024) + "\n")
    with pytest.raises(MoorwiseError) as caught:
        load_config(oversized, required=True)
    assert caught.value.code == "config_too_large"

    binary = tmp_path / "binary.toml"
    binary.write_bytes(b"db = \xff\n")
    with pytest.raises(MoorwiseError) as caught:
        load_config(binary, required=True)
    assert caught.value.code == "config_invalid"

    with pytest.raises(MoorwiseError) as caught:
        load_config(tmp_path, required=True)
    assert caught.value.code == "config_unreadable"


def test_flat_parser_subset_for_python_310(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    parsed = _parse_flat_toml(
        "# comment\ndb = \"a#b.db\" # trailing\nactor = 'front-desk'\njson = false\n",
        path,
    )
    assert parsed == {"db": "a#b.db", "actor": "front-desk", "json": False}
    for text in (
        'db = "a.db"\ndb = "b.db"\n',  # duplicate key
        '[section]\ndb = "a.db"\n',  # tables are not in the subset
        "db = 123\n",  # numbers are not config values
        'db = "unterminated\n',
        "not a setting\n",
    ):
        with pytest.raises(MoorwiseError) as caught:
            _parse_flat_toml(text, path)
        assert caught.value.code == "config_invalid"
        assert "line" in caught.value.message


def test_choose_config_path_precedence(tmp_path: Path) -> None:
    flag = tmp_path / "flag.toml"
    env = tmp_path / "env.toml"
    assert choose_config_path(str(flag), {"MOORWISE_CONFIG": str(env)}) == (flag, True)
    assert choose_config_path(None, {"MOORWISE_CONFIG": str(env)}) == (env, True)
    assert choose_config_path("", {"MOORWISE_CONFIG": ""})[1] is False
    xdg = tmp_path / "xdg"
    assert default_config_path({"XDG_CONFIG_HOME": str(xdg)}) == (xdg / "harborlog" / "config.toml")
    assert default_config_path({}) == Path.home() / ".config" / "harborlog" / "config.toml"


def test_config_supplies_db_actor_and_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "marina.db"
    config = write_config(tmp_path, f'db = "{_toml_path(db)}"\nactor = "front-desk"\njson = true\n')
    assert main(["--config", str(config), "init"]) == 0
    capsys.readouterr()
    assert (
        main(
            [
                "--config",
                str(config),
                "customer",
                "add",
                "--name",
                "Ada",
                "--email",
                "ada@example.com",
            ]
        )
        == 0
    )
    created = json.loads(capsys.readouterr().out)  # json came from the config
    assert created["name"] == "Ada"
    assert main(["--config", str(config), "audit", "list"]) == 0
    entries = json.loads(capsys.readouterr().out)
    assert {entry["actor"] for entry in entries} == {"front-desk"}


def test_flag_and_environment_override_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config_db = tmp_path / "config.db"
    env_db = tmp_path / "env.db"
    flag_db = tmp_path / "flag.db"
    config = write_config(tmp_path, f'db = "{_toml_path(config_db)}"\njson = true\n')

    monkeypatch.setenv("MOORWISE_DB", str(env_db))
    assert main(["--config", str(config), "init"]) == 0
    assert env_db.exists() and not config_db.exists()

    assert main(["--config", str(config), "--db", str(flag_db), "init"]) == 0
    assert flag_db.exists()
    capsys.readouterr()

    # --no-json overrides config json = true: output is text, not JSON.
    assert main(["--config", str(config), "--db", str(flag_db), "--no-json", "doctor"]) == 0
    assert not capsys.readouterr().out.lstrip().startswith("{")


def test_config_error_log_and_log_format(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "marina.db"
    log = tmp_path / "errors.jsonl"
    config = write_config(
        tmp_path,
        f'db = "{_toml_path(db)}"\nerror_log = "{_toml_path(log)}"\nlog_format = "json"\n',
    )
    assert main(["--config", str(config), "--verbose", "init"]) == 0
    outcome = json.loads(capsys.readouterr().err.strip().splitlines()[-1])
    assert outcome["event"] == "command_outcome"

    assert main(["--config", str(config), "customer", "show", "99"]) == 1
    capsys.readouterr()
    record = json.loads(log.read_text(encoding="utf-8").strip())
    assert record["code"] == "customer_not_found"

    # An explicit empty --error-log disables the config error log.
    assert main(["--config", str(config), "--error-log", "", "customer", "show", "98"]) == 1
    capsys.readouterr()
    assert len(log.read_text(encoding="utf-8").strip().splitlines()) == 1


def test_default_location_and_env_location_are_read(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    db = tmp_path / "marina.db"
    default = tmp_path / "xdg" / "harborlog" / "config.toml"
    default.parent.mkdir(parents=True)
    default.write_text(f'db = "{_toml_path(db)}"\n', encoding="utf-8")
    assert main(["init"]) == 0
    assert db.exists()
    capsys.readouterr()

    env_db = tmp_path / "env-config.db"
    env_config = write_config(tmp_path, f'db = "{_toml_path(env_db)}"\n')
    monkeypatch.setenv("MOORWISE_CONFIG", str(env_config))
    assert main(["init"]) == 0
    assert env_db.exists()


def test_named_missing_or_invalid_config_exits_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--config", str(tmp_path / "missing.toml"), "--json", "init"]) == 2
    assert json.loads(capsys.readouterr().err)["error"] == "config_not_found"

    invalid = write_config(tmp_path, 'log_format = "xml"\n')
    assert main(["--config", str(invalid), "init"]) == 2
    assert "config_invalid_value" in capsys.readouterr().err


def test_version_ignores_a_broken_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("MOORWISE_CONFIG", str(tmp_path / "missing.toml"))
    with pytest.raises(SystemExit) as caught:
        main(["--version"])
    assert caught.value.code == 0
    assert capsys.readouterr().out.strip()
