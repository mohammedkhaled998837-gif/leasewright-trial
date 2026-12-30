"""The guards this repository promises to keep, checked mechanically.

A deleted test file leaves no trace in a green gate, and a document that loses the section
an operator depends on still renders. `guards.json` records what exists - every test file
with its test count, every guard document with its headings - and this test fails when any of
it goes missing or shrinks. Adding is always allowed; the record moves up.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
GUARDS = json.loads((REPO_ROOT / "guards.json").read_text(encoding="utf-8"))


def test_every_recorded_test_file_is_still_there() -> None:
    missing = [name for name in GUARDS["test_files"] if not (REPO_ROOT / name).exists()]
    assert missing == []


def test_no_test_file_lost_tests() -> None:
    shrunk: list[str] = []
    for name, recorded in GUARDS["test_files"].items():
        path = REPO_ROOT / name
        if not path.exists():
            continue
        current = len(re.findall(r"^def test_", path.read_text(encoding="utf-8"), re.M))
        if current < recorded:
            shrunk.append(f"{name}: {recorded} -> {current}")
    assert shrunk == []


def test_every_test_file_on_disk_is_recorded() -> None:
    """A new file has to be registered, so it cannot quietly replace an older one."""
    on_disk = {path.name for path in (REPO_ROOT / "tests").glob("test_*.py")}
    recorded = {Path(name).name for name in GUARDS["test_files"]}
    assert on_disk - recorded == set()


def test_the_total_only_moves_up() -> None:
    current = sum(
        len(re.findall(r"^def test_", path.read_text(encoding="utf-8"), re.M))
        for path in (REPO_ROOT / "tests").glob("test_*.py")
    )
    assert current >= GUARDS["test_functions"]


def test_every_guard_document_exists_and_keeps_its_headings() -> None:
    problems: list[str] = []
    for name, headings in GUARDS["documents"].items():
        path = REPO_ROOT / name
        if not path.exists():
            problems.append(f"{name}: missing")
            continue
        text = path.read_text(encoding="utf-8")
        problems.extend(
            f"{name}: lost heading {heading!r}" for heading in headings if heading not in text
        )
    assert problems == []


def test_every_document_on_disk_is_a_recorded_guard() -> None:
    on_disk = {"README.md", "CONTRIBUTING.md"} | {
        path.relative_to(REPO_ROOT).as_posix() for path in (REPO_ROOT / "docs").glob("*.md")
    }
    assert on_disk - set(GUARDS["documents"]) == set()
