"""Every command in the parser runs once and answers.

The suite tests the commands people wrote tests for. A command nobody called since it was
written can raise a TypeError for months and the gate stays green, because nothing ever
invoked it. This walks the parser, builds the shortest legal command line for every leaf, runs
it against a seeded database, and requires an answer: a message, and either success or a
refusal the program itself chose. An unhandled exception is the failure.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Any

import click
import pytest
from click.testing import CliRunner

from leasewright.cli import main
from test_cli import run_cli, seed

# What a required parameter of each kind is given. The names are the ones the commands use.
BY_NAME = {
    "pool_id": "1",
    "payment_id": "1",
    "entity_id": "1",
    "lease_code": "L-1",
    "lease": "L-1",
    "property_code": "P1",
    "property": "P1",
    "code": "P1",
    "unit_code": "A-1",
    "unit": "A-1",
    "party_code": "T1",
    "tenant": "T1",
    "charge_code": "CAM",
    "number": "L-1/2026-01",
    "month": "2026-02",
    "month_text": "2026-02",
    "reason": "the guard needs a reason",
    "name": "Operating",
    "status": "draft",
    "level": "1",
    "kind": "rent",
    "basis": "area",
    "method": "cash",
    "period_start": "2026-01-01",
    "period_end": "2026-01-31",
    "as_of": "2026-02-01",
    "day": "2026-02-10",
    "received_on": "2026-02-01",
    "from": "2026-01-01",
    "to": "2026-01-31",
    "start": "2026-01-01",
    "end": "2026-12-31",
}


def _value_for(param: click.Parameter, name: str, tmp_dir: str) -> Any:
    """The shortest legal value for one required parameter."""
    if name in BY_NAME:
        return BY_NAME[name]
    if isinstance(param.type, click.Choice):
        return param.type.choices[0]
    if isinstance(param.type, (click.IntRange, click.types.IntParamType)):
        return "1"
    if isinstance(param.type, click.types.DateTime):
        return "2026-02-01"
    if isinstance(param.type, click.Path):
        return f"{tmp_dir}/out.csv"
    return "1"


def _command_line(command: click.Command, prefix: list[str], tmp_dir: str) -> list[str] | None:
    """The arguments this command needs, or None when one cannot be guessed."""
    parts = [*prefix]
    for param in command.params:
        if not param.required:
            continue
        if isinstance(param, click.Argument):
            parts.append(_value_for(param, param.name or "", tmp_dir))
        elif isinstance(param, click.Option):
            value = _value_for(param, param.name or "", tmp_dir)
            parts.extend([param.opts[0], str(value)])
        else:  # pragma: no cover - click has no other required parameter kind
            return None
    return parts


def _leaves(
    command: click.Command, prefix: list[str] | None = None
) -> list[tuple[click.Command, list[str]]]:
    prefix = prefix or []
    children = getattr(command, "commands", {})
    if not children:
        return [(command, prefix)]
    found: list[tuple[click.Command, list[str]]] = []
    for name, child in children.items():
        found.extend(_leaves(child, [*prefix, name]))
    return found


def test_every_command_answers_instead_of_raising(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The command walk uses relative file arguments for backup and restore.
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    db_path = str(tmp_path / "roll.db")
    seed(runner, db_path)

    crashed: list[str] = []
    silent: list[str] = []
    answered = 0
    for command, path in _leaves(_main()):
        line = _command_line(command, path, str(tmp_path))
        if line is None:  # pragma: no cover - defensive
            continue
        result = run_cli(runner, db_path, *line)
        name = " ".join(path)
        # A refusal is an answer: the program printed a reason and chose an exit code. Anything
        # else that escapes - a TypeError, an AttributeError, a KeyError - is a command that was
        # never run by anything before this test.
        if result.exception is not None and not isinstance(result.exception, SystemExit):
            crashed.append(f"{name}: {type(result.exception).__name__}: {result.exception}")
        elif not result.output.strip():
            silent.append(name)
        else:
            answered += 1
    assert crashed == []
    assert silent == []
    assert answered >= 100


def _main() -> click.Command:
    return main


def test_restore_releases_every_command_connection_before_replacement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner = CliRunner()
    live = tmp_path / "roll.db"
    copy = tmp_path / "backup.db"
    connections: list[sqlite3.Connection] = []
    connect = sqlite3.connect
    replace = os.replace
    replaced: list[Path] = []

    def track(*args: Any, **kwargs: Any) -> sqlite3.Connection:
        connection: sqlite3.Connection = connect(*args, **kwargs)
        connections.append(connection)
        return connection

    def check_closed(source: Path, target: Path) -> None:
        assert connections
        for connection in connections:
            with pytest.raises(sqlite3.ProgrammingError, match="closed"):
                connection.execute("SELECT 1")
        replace(source, target)
        replaced.append(target)

    monkeypatch.setattr(sqlite3, "connect", track)
    assert run_cli(runner, str(live), "admin", "migrate").exit_code == 0
    assert run_cli(runner, str(live), "admin", "backup", str(copy)).exit_code == 0
    monkeypatch.setattr(os, "replace", check_closed)
    result = run_cli(runner, str(live), "admin", "restore", str(copy))
    assert result.exit_code == 0, result.exception
    assert live in replaced
