"""The release script refuses more often than it tags, and that is the point.

A tag cannot be taken back, so every refusal here is a mistake that never reached the
history: an uncommitted change, a version that disagrees with the package or the changelog, a
version already released, or a red gate.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "release.py"
spec = importlib.util.spec_from_file_location("release_script", SCRIPT)
assert spec is not None and spec.loader is not None
release = importlib.util.module_from_spec(spec)
sys.modules["release_script"] = release
spec.loader.exec_module(release)


def git_output(status: str = "", tag: str = "") -> Any:
    def reader(command: Any) -> str:
        if list(command[:2]) == ["git", "status"]:
            return status
        if list(command[:2]) == ["git", "tag"]:
            return tag
        return ""

    return reader


@pytest.fixture(autouse=True)
def gate_record_in_tmp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The record belongs in .git in real use, and in a temporary file in a test."""
    location = tmp_path / "gates.json"
    monkeypatch.setattr(release, "GATE_RECORD", location)
    return location


def runner(codes: dict[str, int] | None = None) -> Any:
    """A gate runner that answers from a map of command -> exit code, and records calls."""
    codes = codes or {}
    calls: list[tuple[str, ...]] = []

    def run(command: Any) -> int:
        calls.append(tuple(command))
        key = " ".join(command)
        return codes.get(key, 0)

    run.calls = calls  # type: ignore[attr-defined]
    return run


GREEN = {
    "tests": 0,
    "lint": 0,
    "format": 0,
    "types": 0,
    "security": 0,
}
GATE_COMMANDS = [command for _, command in release.GATES]


def test_a_clean_tree_at_the_right_version_is_tagged() -> None:
    run = runner()
    refusals = release.release(
        release.package_version(),
        runner=run,
        git_output=git_output(),
        gates=release.GATES,
    )
    assert refusals == []
    assert run.calls[-2][:3] == ("git", "tag", "-a")
    assert run.calls[-1][:3] == ("git", "bundle", "create")


def test_the_tag_is_followed_by_a_bundle_of_every_commit() -> None:
    """A tree alone tells a measurement nothing about the history behind it."""
    run = runner()
    refusals = release.release(
        release.package_version(), runner=run, git_output=git_output(), gates=release.GATES
    )
    assert refusals == []
    bundle = [call for call in run.calls if call[:2] == ("git", "bundle")]
    assert bundle == [("git", "bundle", "create", str(release.BUNDLE), "--all")]
    assert run.calls.index(bundle[0]) > run.calls.index(
        next(call for call in run.calls if call[:2] == ("git", "tag"))
    )


def test_a_bundle_that_fails_is_reported_and_the_tag_stays() -> None:
    """The tag is already a claim; a failed bundle is reported, never paid for by moving it."""
    command = f"git bundle create {release.BUNDLE} --all"
    run = runner({command: 1})
    refusals = release.release(
        release.package_version(), runner=run, git_output=git_output(), gates=release.GATES
    )
    assert [refusal.check for refusal in refusals] == ["bundle"]
    assert "not retracted" in refusals[0].detail
    assert len([call for call in run.calls if call[:2] == ("git", "tag")]) == 1


def test_uncommitted_changes_stop_the_release() -> None:
    refusals = release.release(
        release.package_version(),
        runner=runner({"git diff --quiet": 1}),
        git_output=git_output(),
        gates=release.GATES,
    )
    assert [refusal.check for refusal in refusals] == ["working tree"]


def test_a_version_that_disagrees_with_the_package_stops_the_release() -> None:
    refusals = release.release(
        "9.9.9", runner=runner(), git_output=git_output(), gates=release.GATES
    )
    assert "package version" in [refusal.check for refusal in refusals]
    assert "changelog" in [refusal.check for refusal in refusals]


def test_a_version_that_is_already_tagged_is_never_recreated() -> None:
    version = release.package_version()
    refusals = release.release(
        version,
        runner=runner(),
        git_output=git_output(tag=f"v{version}\n"),
        gates=release.GATES,
    )
    assert [refusal.check for refusal in refusals] == ["tag"]


@pytest.mark.parametrize("failing", ["tests", "lint", "format", "types", "security"])
def test_a_red_gate_stops_the_release(failing: str) -> None:
    version = release.package_version()
    codes = dict.fromkeys((" ".join(command) for command in GATE_COMMANDS), 0)
    for name, command in release.GATES:
        if name == failing:
            codes[" ".join(command)] = 1
            if name == "tests":
                # The suite runs in parts, so a red suite is one red part.
                codes[" ".join(release.test_part_commands()[0])] = 1
    run = runner(codes)
    refusals = release.release(version, runner=run, git_output=git_output(), gates=release.GATES)
    assert [refusal.check for refusal in refusals] == [failing]
    assert not any(call[:2] == ("git", "tag") for call in run.calls)


def test_a_dry_run_runs_every_gate_and_makes_no_tag() -> None:
    run = runner()
    refusals = release.release(
        release.package_version(), runner=run, git_output=git_output(), dry_run=True
    )
    assert refusals == []
    record = release.read_record()
    assert record is not None
    assert sorted(record["results"]) == sorted(name for name, _command in release.GATES)
    assert all(record["results"].values())
    assert not any(call[:2] == ("git", "tag") for call in run.calls)


def test_the_version_readers_agree_with_the_tree() -> None:
    assert release.package_version() == release.changelog_version()


def _git_repo(tmp_path: Path) -> Path:
    """A repository with one committed file, made with git itself rather than a mock."""
    repo = tmp_path / "repo"
    repo.mkdir()
    env = {
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "test@example.invalid",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "test@example.invalid",
        "PATH": "/usr/bin:/bin",
    }
    for command in (
        ["git", "init", "-q"],
        ["git", "add", "tracked.txt"],
        ["git", "commit", "-q", "-m", "seed"],
    ):
        if command[1] == "add":
            (repo / "tracked.txt").write_text("one\n", encoding="utf-8")
        subprocess.run(command, cwd=repo, check=True, env=env, capture_output=True)
    return repo


def _problems_in(repo: Path) -> list[str]:
    def run(command: list[str]) -> int:
        return subprocess.run(
            command, cwd=repo, check=False, capture_output=True, text=True
        ).returncode

    def output(command: list[str]) -> str:
        return subprocess.run(command, cwd=repo, check=False, capture_output=True, text=True).stdout

    return list(release.tree_problems(run, output))


def test_a_touched_file_is_not_a_change(tmp_path: Path) -> None:
    """A new timestamp is not an edit: the answer has to be about the content."""
    repo = _git_repo(tmp_path)
    os.utime(repo / "tracked.txt", (2_000_000_000, 2_000_000_000))
    assert _problems_in(repo) == []


def test_a_change_behind_a_fresh_timestamp_is_still_caught(tmp_path: Path) -> None:
    """The stale-stat case: the file is edited and given a new timestamp at once."""
    repo = _git_repo(tmp_path)
    (repo / "tracked.txt").write_text("two\n", encoding="utf-8")
    os.utime(repo / "tracked.txt", (2_000_000_000, 2_000_000_000))
    problems = _problems_in(repo)
    assert problems == ["there are unstaged changes"]


def test_a_staged_change_is_caught(tmp_path: Path) -> None:
    repo = _git_repo(tmp_path)
    (repo / "tracked.txt").write_text("staged\n", encoding="utf-8")
    subprocess.run(["git", "add", "tracked.txt"], cwd=repo, check=True, capture_output=True)
    assert _problems_in(repo) == ["there are staged changes"]


def test_an_untracked_file_is_caught(tmp_path: Path) -> None:
    repo = _git_repo(tmp_path)
    (repo / "new.txt").write_text("new\n", encoding="utf-8")
    assert _problems_in(repo) == ["there are untracked files"]


def test_the_suite_runs_in_parts_over_the_same_files() -> None:
    """Splitting the gate is about the length of one call, never about fewer tests."""
    parts = release.test_part_commands()
    assert len(parts) > 1
    covered: list[str] = []
    for part in parts:
        files = [item for item in part if item.startswith("tests/")]
        assert files, part
        covered.extend(files)
    on_disk = sorted(
        f"tests/{path.name}" for path in (release.REPO_ROOT / "tests").glob("test_*.py")
    )
    assert sorted(covered) == on_disk
    assert len(covered) == len(set(covered))
    assert all("--cov-append" in part for part in parts)
    assert "--cov-fail-under=88" in parts[-1]
    assert not any("--cov-fail-under" in part for part in parts[:-1])


def test_coverage_data_is_erased_before_the_parts_run() -> None:
    """A leftover coverage file from an earlier run would count towards this tree."""
    run = runner()
    release.release(
        release.package_version(), runner=run, git_output=git_output(), gates=release.GATES
    )
    erase = [index for index, call in enumerate(run.calls) if call[:3] == ("uv", "run", "coverage")]
    first_part = next(
        index for index, call in enumerate(run.calls) if call[:3] == ("uv", "run", "pytest")
    )
    assert erase and erase[0] < first_part


def test_a_record_for_another_commit_is_never_reused() -> None:
    """A commit never takes a tag on another commit's gates."""
    gates = release.GATES
    release.write_record(head="a" * 40, gates=gates, results=dict.fromkeys(_names(gates), True))
    refusals = release.check_record(release.read_record(), head="b" * 40, gates=gates)
    assert [refusal.check for refusal in refusals] == ["gate record"]
    assert "another commit's gates" in refusals[0].detail


def test_a_record_older_than_half_an_hour_is_refused() -> None:
    gates = release.GATES
    release.write_record(
        head="a" * 40, gates=gates, results=dict.fromkeys(_names(gates), True), now=1000.0
    )
    refusals = release.check_record(
        release.read_record(), head="a" * 40, gates=gates, now=1000.0 + 31 * 60
    )
    assert [refusal.check for refusal in refusals] == ["gate record"]
    assert "minutes old" in refusals[0].detail


def test_a_hand_edited_record_is_refused() -> None:
    """The record carries a hash over itself, so editing a result breaks it."""
    gates = release.GATES
    release.write_record(head="a" * 40, gates=gates, results=dict.fromkeys(_names(gates), True))
    record = release.read_record()
    assert record is not None
    record["results"]["lint"] = False
    refusals = release.check_record(record, head="a" * 40, gates=gates)
    assert [refusal.check for refusal in refusals] == ["gate record"]
    assert "changed by hand" in refusals[0].detail


def test_a_record_missing_a_gate_is_refused() -> None:
    gates = release.GATES
    results = dict.fromkeys(_names(gates), True)
    results.pop("types")
    release.write_record(head="a" * 40, gates=gates, results=results)
    refusals = release.check_record(release.read_record(), head="a" * 40, gates=gates)
    assert [refusal.check for refusal in refusals] == ["gate record"]
    assert "no result for" in refusals[0].detail


def test_a_record_for_a_different_gate_list_is_refused() -> None:
    gates = release.GATES
    release.write_record(head="a" * 40, gates=gates, results=dict.fromkeys(_names(gates), True))
    refusals = release.check_record(
        release.read_record(), head="a" * 40, gates=(("tests", ("uv", "run", "pytest")),)
    )
    assert [refusal.check for refusal in refusals] == ["gate record"]
    assert "gate list changed" in refusals[0].detail


def test_reusing_the_record_skips_the_gates_but_not_the_tag() -> None:
    gates = release.GATES
    release.write_record(head="", gates=gates, results=dict.fromkeys(_names(gates), True))
    run = runner()
    refusals = release.release(
        release.package_version(),
        runner=run,
        git_output=git_output(),
        gates=gates,
        reuse_gates=True,
    )
    assert refusals == []
    assert not any(call[:3] == ("uv", "run", "pytest") for call in run.calls)
    assert any(call[:2] == ("git", "tag") for call in run.calls)


def test_a_commit_made_after_the_gates_blocks_the_tag() -> None:
    """The gates passed on one commit; if HEAD moved, the tag is refused and nothing is tagged."""
    gates = release.GATES
    heads = iter(["a" * 40, "b" * 40])

    def moving(command: Any) -> str:
        if list(command[:2]) == ["git", "rev-parse"]:
            return next(heads)
        return ""

    run = runner()
    refusals = release.release(
        release.package_version(), runner=run, git_output=moving, gates=gates
    )
    assert [refusal.check for refusal in refusals] == ["gate record"]
    assert not any(call[:2] == ("git", "tag") for call in run.calls)


def _names(gates: Any) -> list[str]:
    return [name for name, _command in gates]
