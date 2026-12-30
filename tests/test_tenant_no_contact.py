"""Tenants on a running lease with no way to reach them."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from leasewright.db.connection import Database
from test_cli import run_cli, seed


def test_a_running_tenant_with_no_contact_is_reported(tmp_path: Path) -> None:
    """A tenant with no email and no phone is one the arrears letters silently skip."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    Database.open(db_path).execute("UPDATE leases SET status = 'active' WHERE code = 'L-1'")
    Database.open(db_path).execute("UPDATE parties SET email = NULL, phone = NULL")
    result = run_cli(
        runner, db_path, "--json", "report", "tenant-no-contact", "--as-of", "2026-06-01"
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["unreachable"] == 1
    assert payload["leases"][0]["party_code"] == "T1"


def test_a_tenant_with_an_email_is_not_reported(tmp_path: Path) -> None:
    """An email on file is a way to reach the tenant, so the lease is not reported."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    Database.open(db_path).execute("UPDATE leases SET status = 'active' WHERE code = 'L-1'")
    Database.open(db_path).execute("UPDATE parties SET phone = NULL, email = 'a@b.example'")
    result = run_cli(
        runner, db_path, "--json", "report", "tenant-no-contact", "--as-of", "2026-06-01"
    )
    assert json.loads(result.output)["total"]["unreachable"] == 0
