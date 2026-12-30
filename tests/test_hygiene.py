"""Guard tests: the tracked tree stays product-only, and .gitignore keeps it that way.

These run in CI and fail the build if an internal note, a secret, a build
artifact or an environment file ever reaches a commit.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent

FORBIDDEN_NAMES = {
    "STATE.md",
    "TODO.md",
    "PLAN.md",
    "NOTES.md",
    "SCRATCH.md",
    ".env",
}
FORBIDDEN_SUFFIXES = (".log", ".pyc", ".orig", ".rej", ".swp", ".swo")
FORBIDDEN_PARTS = {"__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache", "htmlcov", ".venv"}
# Built from fragments so this file does not match its own scan.
SECRET_MARKERS = (
    "OPENROUTER_API" + "_KEY=",
    "sk-or" + "-v1-",
    "BEGIN RSA" + " PRIVATE KEY",
    "AK" + "IA",
)


def tracked_files() -> list[str]:
    result = subprocess.run(
        ["git", "ls-files"], cwd=REPO_ROOT, capture_output=True, text=True, check=True
    )
    return [line for line in result.stdout.splitlines() if line]


def test_no_internal_notes_are_tracked() -> None:
    offenders = [
        path
        for path in tracked_files()
        if Path(path).name in FORBIDDEN_NAMES
        or Path(path).name.endswith(FORBIDDEN_SUFFIXES)
        or FORBIDDEN_PARTS & set(Path(path).parts)
    ]
    assert offenders == [], f"internal notes or artifacts are tracked: {offenders}"


def test_no_secret_shaped_strings_are_tracked() -> None:
    offenders: list[str] = []
    for path in tracked_files():
        if path.endswith((".png", ".jpg", ".pdf", ".zip", ".lock")):
            continue
        text = (REPO_ROOT / path).read_text(encoding="utf-8", errors="ignore")
        if any(marker in text for marker in SECRET_MARKERS):
            offenders.append(path)
    assert offenders == [], f"secret-shaped strings found in: {offenders}"


@pytest.mark.parametrize(
    "pattern",
    [
        ".env",
        "*.log",
        "__pycache__/",
        ".pytest_cache/",
        ".ruff_cache/",
        ".mypy_cache/",
        ".coverage",
        "htmlcov/",
        "dist/",
        "build/",
        "*.egg-info/",
        ".venv/",
        "node_modules/",
        ".DS_Store",
        "STATE.md",
        "TODO.md",
        "PLAN.md",
        "NOTES.md",
        "SCRATCH.md",
    ],
)
def test_gitignore_covers_the_pattern(pattern: str) -> None:
    text = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert pattern in text, f".gitignore must cover {pattern}"


def test_env_example_is_tracked_while_env_files_are_not() -> None:
    tracked = tracked_files()
    assert ".env.example" in tracked
    assert not [
        path for path in tracked if Path(path).name.startswith(".env.") and path != ".env.example"
    ]


def test_no_working_notes_directory_is_tracked() -> None:
    assert not [path for path in tracked_files() if path.endswith("-work") or "-work/" in path]


def test_no_database_or_journal_file_is_tracked() -> None:
    """A database is state, not source: a committed one is a stale copy of somebody's runs."""
    tracked = subprocess.run(
        ["git", "ls-files"], cwd=REPO_ROOT, capture_output=True, text=True, check=True
    ).stdout.split()
    offenders = [
        name for name in tracked if name.endswith((".db", ".db-wal", ".db-shm", "-wal", "-shm"))
    ]
    assert offenders == [], f"database files are tracked: {offenders}"


def test_the_ignore_file_covers_a_database() -> None:
    """Ignoring it is what keeps the next run's database out of the index."""
    text = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    for pattern in ("*.db", "*.db-wal", "*.db-shm"):
        assert pattern in text, f".gitignore does not cover {pattern}"


def test_every_dependency_carries_an_upper_bound() -> None:
    """A range is what the code was tested against; an open floor is a promise nobody checked."""
    text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    open_ended = [
        line.strip()
        for line in text.splitlines()
        if '"' in line and ">=" in line and "<" not in line and line.strip().startswith('"')
    ]
    assert open_ended == [], f"dependencies without an upper bound: {open_ended}"


def test_the_clean_install_gate_is_in_the_workflow() -> None:
    """The gate that installs from scratch runs on every push, not only when remembered."""
    workflow = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "scripts/clean_install.py" in workflow
