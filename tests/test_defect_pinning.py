"""No test is allowed to keep a defect alive by expecting it.

A wrong number written into a test reads as the specification: the suite goes green, the
defect stops being visible, and every later fix looks like a regression. So a test that
carries a comment saying the behaviour is wrong, temporary or known-broken fails here, and
the fix has to change the expectation in the same commit.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TESTS = REPO_ROOT / "tests"
SELF = Path(__file__).name

MARKERS = (
    "known bug",
    "known issue",
    "known defect",
    "for now",
    "temporarily",
    "currently returns",
    "currently counts",
    "currently shows",
    "fixme",
    "workaround",
    "pins the old",
    "expected to be wrong",
)


def _test_files() -> list[Path]:
    return sorted(path for path in TESTS.glob("test_*.py") if path.name != SELF)


def test_no_test_keeps_a_known_defect_as_its_expectation() -> None:
    offenders: list[str] = []
    for path in _test_files():
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            lowered = line.lower()
            if not lowered.lstrip().startswith("#"):
                continue
            offenders.extend(
                f"{path.name}:{number}: {marker}" for marker in MARKERS if marker in lowered
            )
    assert offenders == []


def test_the_scan_reads_the_whole_suite() -> None:
    """A scanner that reads nothing passes for the wrong reason."""
    files = _test_files()
    assert len(files) > 50
    assert any("def test_" in path.read_text(encoding="utf-8") for path in files)
    assert re.search(r"^def test_", (TESTS / SELF).read_text(encoding="utf-8"), re.MULTILINE)
