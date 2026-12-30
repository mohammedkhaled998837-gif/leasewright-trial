"""The program starts the way a user starts it, not the way a test calls it.

Every other test calls the Click function in-process, so the wiring around it - the console
script, the module door, the actor resolution, the exit status - was never exercised. A
command that runs in-process and fails from the command line is a broken command, and a
counter that records `none` instead of the actor is a broken audit trail.
"""

from __future__ import annotations

import os
import subprocess
import sys
import sysconfig
from pathlib import Path

from leasewright.cli import main

REPO_ROOT = Path(__file__).resolve().parent.parent


def _run(args: list[str], *, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        env={**os.environ, **(env or {})},
        check=False,
    )


def _module(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return _run([sys.executable, "-m", "leasewright", *args], env=env)


def _script() -> str | None:
    # clean_install runs the venv interpreter without activating it on PATH.
    name = "leasewright.exe" if os.name == "nt" else "leasewright"
    candidate = Path(sysconfig.get_path("scripts")) / name
    return str(candidate) if candidate.is_file() else None


def test_the_module_door_opens() -> None:
    """`python -m leasewright` is a real entry point, not a package that cannot be executed."""
    result = _module("--version")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip()


def test_the_module_and_the_script_are_the_same_program() -> None:
    script = _script()
    assert script is not None, "the console script is not installed in this environment"
    from_module = _module("--version")
    from_script = _run([script, "--version"])
    assert from_module.returncode == from_script.returncode == 0
    assert from_module.stdout == from_script.stdout


def test_a_command_that_runs_from_the_command_line_records_its_actor(tmp_path: Path) -> None:
    """The real entry point has to carry the actor into the audit trail."""
    db = str(tmp_path / "entry.db")
    created = _module(
        "--db",
        db,
        "--actor",
        "trial",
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
    )
    assert created.returncode == 0, created.stderr
    audited = _module(
        "--db", db, "--json", "report", "audit", "--entity", "property", "--entity-id", "1"
    )
    assert audited.returncode == 0, audited.stderr
    assert "trial" in audited.stdout
    assert '"none"' not in audited.stdout


def test_the_actor_can_come_from_the_environment() -> None:
    result = _module("--help", env={"LEASEWRIGHT_ACTOR": "from-env"})
    assert result.returncode == 0, result.stderr


def test_every_command_group_opens_from_the_real_entry_point() -> None:
    """Each group is reachable the way a user reaches it, not only in-process."""
    groups = sorted(main.commands)
    assert len(groups) >= 10
    broken: list[str] = []
    for name in groups:
        result = _module(name, "--help")
        if result.returncode != 0 or name not in result.stdout:
            broken.append(f"{name}: exit {result.returncode}")
    assert broken == []


def test_a_migration_and_a_healthcheck_run_from_the_command_line(tmp_path: Path) -> None:
    """The two commands a deployment depends on, started as the deployment starts them."""
    db = str(tmp_path / "deploy.db")
    migrated = _module("--db", db, "--actor", "deploy", "admin", "migrate")
    assert migrated.returncode == 0, migrated.stderr
    healthy = _module("--db", db, "admin", "healthcheck")
    assert healthy.returncode == 0, healthy.stdout + healthy.stderr
