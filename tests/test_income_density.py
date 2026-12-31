from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_the_income_is_read_against_the_let_area(tmp_path: Path) -> None:
    """A property with a large shared cost reads low on rent alone, so all billing is weighed."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(runner, db_path, "invoice", "generate", "--lease", "L-1", "--day", "2026-03-01")
    assert run_cli(runner, db_path, "invoice", "issue-all").exit_code == 0
    result = run_cli(
        runner,
        db_path,
        "--json",
        "report",
        "income-density",
        "--from",
        "2026-03-01",
        "--to",
        "2026-03-01",
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload[0]["area_milli_sqm"] > 0
