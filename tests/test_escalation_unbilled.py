"""Escalations whose effective date has passed without an invoice behind them."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from leasewright.db.connection import Database
from test_cli import run_cli, seed


def test_a_step_with_no_invoice_after_it_is_reported(tmp_path: Path) -> None:
    """An escalation whose date is behind us and no invoice follows was never billed."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    Database.open(db_path).execute(
        "INSERT INTO lease_escalations (lease_id, effective_date, kind, percent_bp, created_at) "
        "SELECT id, '2026-01-01', 'fixed_percent', 300, '2026-01-01' FROM leases WHERE code = 'L-1'"
    )
    result = run_cli(
        runner, db_path, "--json", "report", "escalation-unbilled", "--as-of", "2026-06-01"
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["unbilled"] == 1
    assert payload["steps"][0]["lease_code"] == "L-1"
    assert payload["steps"][0]["days_overdue"] == 151


def test_a_step_still_in_the_future_is_not_reported(tmp_path: Path) -> None:
    """A step whose date has not arrived is not behind, so it is not reported."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    Database.open(db_path).execute(
        "INSERT INTO lease_escalations (lease_id, effective_date, kind, percent_bp, created_at) "
        "SELECT id, '2027-01-01', 'fixed_percent', 300, '2026-01-01' FROM leases WHERE code = 'L-1'"
    )
    result = run_cli(
        runner, db_path, "--json", "report", "escalation-unbilled", "--as-of", "2026-06-01"
    )
    assert json.loads(result.output)["total"]["unbilled"] == 0
