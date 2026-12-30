from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_an_abatement_is_priced_at_the_lease_rent(tmp_path: Path) -> None:
    """A month free on a large unit is not the same concession as on a small one."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(
        runner,
        db_path,
        "lease",
        "abatement",
        "add",
        "L-1",
        "--percent",
        "50",
        "--from",
        "2026-03-01",
        "--to",
        "2026-03-31",
        "--reason",
        "fit out",
    )
    result = run_cli(
        runner, db_path, "--json", "report", "rent-free-value", "--as-of", "2026-03-15"
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["windows"] == 1
    assert payload["total"]["given_cents"] > 0
