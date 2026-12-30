"""Running leases whose tenant has no way to receive a statement."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_a_tenant_without_an_email_is_counted(tmp_path: Path) -> None:
    """The seeded tenant has an address and no email, so a statement goes by post."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    result = run_cli(runner, db_path, "--json", "report", "party-contact", "--as-of", "2026-06-01")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["tenants"] >= 1
    assert payload["total"]["without_email"] >= 1


def test_a_tenant_with_an_email_is_not_counted(tmp_path: Path) -> None:
    """Once the address is on the file the statement can leave by email."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    updated = run_cli(
        runner,
        db_path,
        "party",
        "update",
        "--code",
        "T1",
        "--email",
        "tenant@example.com",
    )
    assert updated.exit_code == 0, updated.output
    result = run_cli(runner, db_path, "--json", "report", "party-contact", "--as-of", "2026-06-01")
    payload = json.loads(result.output)
    assert payload["total"]["without_email"] == 0
