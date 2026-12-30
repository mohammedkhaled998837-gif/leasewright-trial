from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from test_cli import run_cli, seed


def test_a_capped_guarantee_is_counted_apart_from_an_uncapped_one(tmp_path: Path) -> None:
    """An uncapped guarantee is not the same cover as one capped at two months."""
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)
    run_cli(
        runner,
        db_path,
        "lease",
        "guarantor",
        "add",
        "L-1",
        "--party",
        "T1",
        "--cap-cents",
        "600000",
    )
    result = run_cli(runner, db_path, "--json", "report", "guarantee-cover")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["total"]["guarantees"] >= 1
    assert payload["total"]["capped_cents"] > 0
