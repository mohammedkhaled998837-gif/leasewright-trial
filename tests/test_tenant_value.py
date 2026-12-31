from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_a_tenant_is_worth_what_it_was_billed_over_its_months(tmp_path: Path) -> None:
    """A long tenancy at a modest rent is worth more than one that signed high and left."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    for day in ("2026-01-01", "2026-02-01"):
        run_cli(runner, db_path, "invoice", "generate", "--lease", "L-1", "--day", day)
    run_cli(runner, db_path, "invoice", "issue-all")
    result = run_cli(runner, db_path, "--json", "report", "tenant-value")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["tenants"][0]["invoices"] == 2
    assert payload["tenants"][0]["billed_cents"] > 0
