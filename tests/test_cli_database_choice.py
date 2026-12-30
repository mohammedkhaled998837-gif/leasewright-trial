"""Which database a command opens, and where its crash is written.

`LEASEWRIGHT_DB` is documented in .env.example, the Dockerfile and docker-compose.yml, and
`--db` ignored it. The crash journal did the opposite and read only the variable, so a run
could journal a crash into a database the command never opened - or into a file it created
beside the working directory.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner

from leasewright.cli import main
from leasewright.db.connection import Database
from leasewright.store.leases import LeaseStore

STAMP_ARGS = ["--actor", "trial"]


def _create_property(runner: CliRunner, args: list[str], env: dict[str, str] | None = None) -> Any:
    return runner.invoke(
        main,
        [
            *args,
            "property",
            "create",
            "--code",
            "P1",
            "--name",
            "Depot",
            "--street",
            "1 Main",
            "--city",
            "Springfield",
            "--country-code",
            "US",
        ],
        env=env,
    )


def test_the_documented_variable_is_the_database_the_command_opens(tmp_path: Path) -> None:
    target = tmp_path / "from-env.db"
    runner = CliRunner()
    result = _create_property(runner, list(STAMP_ARGS), env={"LEASEWRIGHT_DB": str(target)})
    assert result.exit_code == 0, result.output
    assert target.exists()
    handle = Database.open(str(target))
    assert handle.scalar("SELECT count(*) FROM properties") == 1
    handle.close()


def test_the_flag_still_wins_over_the_variable(tmp_path: Path) -> None:
    chosen = tmp_path / "chosen.db"
    ignored = tmp_path / "ignored.db"
    runner = CliRunner()
    result = _create_property(
        runner,
        ["--db", str(chosen), *STAMP_ARGS],
        env={"LEASEWRIGHT_DB": str(ignored)},
    )
    assert result.exit_code == 0, result.output
    assert chosen.exists()
    assert not ignored.exists()


def test_a_crash_is_journalled_in_the_database_the_command_opened(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened = tmp_path / "opened.db"
    elsewhere = tmp_path / "elsewhere.db"
    runner = CliRunner()
    assert _create_property(runner, ["--db", str(opened), *STAMP_ARGS]).exit_code == 0

    def explode(self: LeaseStore, code: str) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(LeaseStore, "by_code", explode)
    result = runner.invoke(
        main,
        ["--db", str(opened), *STAMP_ARGS, "lease", "show", "L-1"],
        env={"LEASEWRIGHT_DB": str(elsewhere)},
    )
    assert result.exit_code != 0

    handle = Database.open(str(opened))
    rows = handle.query("SELECT command, error_code FROM error_journal")
    handle.close()
    assert [row["error_code"] for row in rows] == ["RuntimeError"]
    assert rows[0]["command"] == "lease show"
    assert not elsewhere.exists()
