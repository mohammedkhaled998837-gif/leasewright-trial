"""The version the package reports is the version the repository actually released.

A bump that never lands is silent: `--version` and `admin doctor` keep answering an
older number, and the tag says something else. This pins the three places that must
agree, so a release that forgets one of them fails here instead of in the field.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from leasewright.version import __version__

REPO_ROOT = Path(__file__).resolve().parent.parent
RELEASE = re.compile(r"^## \[(\d+\.\d+\.\d+)\]", re.MULTILINE)


def _as_tuple(version: str) -> tuple[int, ...]:
    """A version compares as numbers, not as text: 0.13.10 comes after 0.13.9.

    Comparing the strings made every release past the ninth patch look older than the one
    before it, which would have blocked the tag it was meant to allow.
    """
    return tuple(int(part) for part in version.split("."))


def _released_versions() -> list[str]:
    text = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    return RELEASE.findall(text)


def test_the_package_version_is_the_newest_changelog_release() -> None:
    released = _released_versions()
    assert released, "the changelog has no released version"
    assert __version__ == released[0], (
        f"package says {__version__}, the changelog's newest release is {released[0]}"
    )


def test_the_pyproject_version_matches_the_package() -> None:
    text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'^version = "([^"]+)"', text, re.MULTILINE)
    assert match is not None
    assert match.group(1) == __version__


def test_the_package_version_is_the_newest_tag() -> None:
    try:
        tags = subprocess.run(
            ["git", "tag", "--list", "v*", "--sort=-v:refname"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split()
    except (OSError, subprocess.CalledProcessError):  # pragma: no cover - no git or no repo
        return
    if not tags:  # pragma: no cover - an exported tree carries no tags
        return
    newest = tags[0].removeprefix("v")
    # A released HEAD is exactly its tag. A tree between releases is the next version, which
    # is what scripts/release.py tags - and that script runs this suite before the tag
    # exists, so equality can only be required of a HEAD that is already tagged.
    at_release = subprocess.run(
        ["git", "describe", "--tags", "--exact-match", "HEAD"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    if at_release == f"v{newest}":
        assert __version__ == newest, (
            f"HEAD is tagged v{newest} but the package says {__version__}: the version bump "
            "is not committed yet, so the gates are running against the released tree. Commit "
            "the bump and run scripts/release.py, which gates the committed tree and then tags it."
        )
    else:
        assert _as_tuple(__version__) > _as_tuple(newest), (
            f"{__version__} is behind the released {newest}"
        )
