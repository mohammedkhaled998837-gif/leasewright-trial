"""The observability surfaces left: logs and the healthcheck, and who reads them."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from click.testing import CliRunner, Result

from leasewright.audit import AuditTrail
from leasewright.cli import main
from leasewright.db.connection import Database
from leasewright.observability import (
    configure_logging,
    log,
)
from leasewright.service.health import HealthService


def run_cli(
    runner: CliRunner, db_path: str, *args: str, env: dict[str, str] | None = None
) -> Result:
    base = ["--db", db_path, "--actor", "trial"]
    return runner.invoke(main, [*base, *args], env=env)


@pytest.fixture
def db_path(tmp_path: Path) -> str:
    return str(tmp_path / "obs.db")


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


def test_a_fresh_database_is_healthy(runner: CliRunner, db_path: str) -> None:
    result = run_cli(runner, db_path, "admin", "healthcheck")
    assert result.exit_code == 0, result.output
    assert "healthy" in result.output


def test_a_database_behind_the_build_fails_the_healthcheck(db_path: str) -> None:
    # A file that is a database but not this schema must not pass silently.
    database = Database.open(db_path)
    try:
        database.execute("CREATE TABLE unrelated (id INTEGER PRIMARY KEY)")
        report = HealthService(database, audit=_audit(database)).check()
    finally:
        database.close()
    assert report.healthy is False
    assert any(check.name == "schema" for check in report.failures)


def _audit(database: Database) -> AuditTrail:
    return AuditTrail(database)


def test_healthcheck_reports_through_the_exit_status(runner: CliRunner, db_path: str) -> None:
    # The quiet form is what a container healthcheck calls: no output, exit only.
    result = run_cli(runner, db_path, "admin", "healthcheck", "--quiet")
    assert result.exit_code == 0
    assert result.output.strip() == ""


def test_an_info_log_line_is_json_on_stderr(runner: CliRunner, db_path: str) -> None:
    result = run_cli(
        runner,
        db_path,
        "admin",
        "healthcheck",
        "--quiet",
        env={"LEASEWRIGHT_LOG_LEVEL": "INFO"},
    )
    assert result.exit_code == 0
    lines = [line for line in result.output.splitlines() if line.strip().startswith("{")]
    assert lines, "INFO level should emit a structured line"
    record = json.loads(lines[-1])
    assert record["event"] == "command_finished"
    assert record["command"] == "admin healthcheck"
    assert record["level"] == "info"


def test_the_default_level_stays_quiet(runner: CliRunner, db_path: str) -> None:
    result = run_cli(runner, db_path, "admin", "healthcheck", "--quiet")
    assert result.output.strip() == ""


def test_configure_logging_accepts_a_stream() -> None:
    buffer = io.StringIO()
    configure_logging(level="INFO", stream=buffer)
    log().info("hello", command="x")
    assert '"event": "hello"' in buffer.getvalue()
    # Leave the process logger as the CLI configures it for the next test.
    configure_logging()
