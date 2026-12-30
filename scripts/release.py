"""The only way a release tag is made.

A tag is a claim that this exact tree is the version it says it is, and the claim cannot be
taken back: tags are never moved and never re-created. So the checks run before the tag
exists, not after it - a clean tree, one version number in the package and in the changelog,
a version nobody has released yet, and every gate green on the tree being tagged.

``python scripts/release.py 0.10.0`` tags. ``--dry-run`` runs every check and stops.

The tag is followed by a bundle of the whole history, because a tag on its own says nothing to
a tool that is handed a working copy: the bundle carries every commit, which is the part of a
repository that cannot be rebuilt from the tree.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
VERSION_FILE = REPO_ROOT / "src" / "leasewright" / "version.py"
CHANGELOG = REPO_ROOT / "CHANGELOG.md"
BUNDLE = Path(tempfile.gettempdir()) / f"{REPO_ROOT.name}.bundle"
# The gate record lives inside .git: it is about this working copy, not about the project, and
# it must never be committed or shipped.
GATE_RECORD = REPO_ROOT / ".git" / "leasewright-release-gates.json"
RECORD_MAX_AGE_SECONDS = 30 * 60
TEST_PARTS = 4

# (name, command). Every one of these has to pass before a tag exists.
# The same five things CI blocks on, over the same scope: a gate that fails a build but lets a
# tag through is a contradiction a reader of the repository can see, and the release is the
# moment the tree is claimed to be good.
GATES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "tests",
        (
            "uv",
            "run",
            "pytest",
            "--cov=leasewright",
            "--cov-branch",
            "--cov-report=term-missing",
            "--cov-fail-under=88",
        ),
    ),
    ("lint", ("uv", "run", "ruff", "check", ".")),
    ("format", ("uv", "run", "ruff", "format", "--check", ".")),
    ("types", ("uv", "run", "mypy", "src", "tests")),
    ("security", ("uv", "run", "ruff", "check", "--select", "S", "src")),
)

Runner = Callable[[Sequence[str]], int]


@dataclass(frozen=True)
class Refusal:
    """One reason the release stops, in the words the operator needs."""

    check: str
    detail: str

    def __str__(self) -> str:
        return f"{self.check}: {self.detail}"


def shell_runner(command: Sequence[str]) -> int:
    return subprocess.run(list(command), cwd=REPO_ROOT, check=False).returncode


def output_runner(command: Sequence[str]) -> str:
    result = subprocess.run(
        list(command), cwd=REPO_ROOT, capture_output=True, text=True, check=False
    )
    return result.stdout


def package_version(text: str | None = None) -> str:
    """The version the package reports, from the one file that holds it."""
    source = VERSION_FILE.read_text(encoding="utf-8") if text is None else text
    match = re.search(r'__version__\s*=\s*"([^"]+)"', source)
    if match is None:
        raise ValueError("version.py has no __version__ line")
    return match.group(1)


def changelog_version(text: str | None = None) -> str:
    """The newest version heading in the changelog, which is the release being made."""
    source = CHANGELOG.read_text(encoding="utf-8") if text is None else text
    match = re.search(r"^## \[(\d+\.\d+\.\d+)\]", source, re.MULTILINE)
    if match is None:
        raise ValueError("the changelog has no version heading")
    return match.group(1)


def tree_problems(
    runner: Runner = shell_runner, git_output: Callable[[Sequence[str]], str] = output_runner
) -> list[str]:
    """What is uncommitted, asked of git rather than read out of `git status` text.

    `git status` can call a tree clean while a file differs, because it trusts the index's
    cached size and timestamp; refreshing the index first makes the answer about the content.
    Staged and untracked files are asked separately, because a quiet `git diff` says nothing
    about either.
    """
    runner(("git", "update-index", "--refresh"))
    problems: list[str] = []
    if runner(("git", "diff", "--quiet")) != 0:
        problems.append("there are unstaged changes")
    if runner(("git", "diff", "--cached", "--quiet")) != 0:
        problems.append("there are staged changes")
    if git_output(("git", "ls-files", "--others", "--exclude-standard")).strip():
        problems.append("there are untracked files")
    return problems


def check_tree(version: str, *, problems: list[str], package: str, changelog: str) -> list[Refusal]:
    """The three things that must be true of the tree before anything else is asked."""
    refusals: list[Refusal] = []
    if problems:
        refusals.append(Refusal("working tree", "uncommitted changes: " + "; ".join(problems)))
    if package != version:
        refusals.append(
            Refusal("package version", f"version.py says {package}, the release is {version}")
        )
    if changelog != version:
        refusals.append(
            Refusal("changelog", f"the newest entry is {changelog}, the release is {version}")
        )
    return refusals


def test_part_commands(parts: int = TEST_PARTS) -> tuple[tuple[str, ...], ...]:
    """The suite as several calls, so one slow file cannot run the whole gate past its budget.

    Same files, same coverage threshold, same run: each part appends to the same coverage data
    and the last one reports it. Splitting is about the length of a single call, never about
    running fewer tests.
    """
    files = sorted(path.name for path in (REPO_ROOT / "tests").glob("test_*.py"))
    if not files:
        return ()
    size = -(-len(files) // max(parts, 1))
    groups = [files[start : start + size] for start in range(0, len(files), size)]
    commands: list[tuple[str, ...]] = []
    for index, group in enumerate(groups):
        last = index == len(groups) - 1
        report = "term-missing" if last else ""
        command = [
            "uv",
            "run",
            "pytest",
            "--cov=leasewright",
            "--cov-branch",
            "--cov-append",
            f"--cov-report={report}",
            *(f"tests/{name}" for name in group),
            "-q",
        ]
        if last:
            command.append("--cov-fail-under=88")
        commands.append(tuple(command))
    return tuple(commands)


def _record_digest(payload: dict[str, Any]) -> str:
    """A hash over everything but the hash, so a hand-edited record is not the same record."""
    body = {key: value for key, value in payload.items() if key != "digest"}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode("utf-8")).hexdigest()


def write_record(
    *,
    head: str,
    gates: Sequence[tuple[str, tuple[str, ...]]],
    results: dict[str, bool],
    now: float | None = None,
    path: Path | None = None,
) -> dict[str, Any]:
    """Record which gates passed on which commit, so a second phase can trust it."""
    payload: dict[str, Any] = {
        "head": head,
        "gates": [{"name": name, "command": list(command)} for name, command in gates],
        "results": results,
        "written_at": time.time() if now is None else now,
    }
    payload["digest"] = _record_digest(payload)
    location = GATE_RECORD if path is None else path
    location.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return payload


def read_record(path: Path | None = None) -> dict[str, Any] | None:
    location = GATE_RECORD if path is None else path
    try:
        loaded: dict[str, Any] = json.loads(location.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return loaded


def _identity_refusals(
    record: dict[str, Any] | None,
    *,
    head: str,
    gates: Sequence[tuple[str, tuple[str, ...]]],
) -> list[Refusal]:
    """Whether this record is about this commit and this gate list at all."""
    if record is None:
        return [Refusal("gate record", "there is no gate record; run the gates")]
    if record.get("digest") != _record_digest(record):
        return [Refusal("gate record", "the record was changed by hand; run the gates")]
    if record.get("head") != head:
        return [
            Refusal(
                "gate record",
                f"the record is for {record.get('head')}, HEAD is {head}; a commit never takes a "
                "tag on another commit's gates",
            )
        ]
    recorded = [
        {"name": item.get("name"), "command": item.get("command")}
        for item in record.get("gates", [])
    ]
    expected = [{"name": name, "command": list(command)} for name, command in gates]
    if recorded != expected:
        return [Refusal("gate record", "the gate list changed since the record; run the gates")]
    return []


def _result_refusals(
    record: dict[str, Any], *, gates: Sequence[tuple[str, tuple[str, ...]]], now: float | None
) -> list[Refusal]:
    """Whether every gate passed in the record and the record is still fresh."""
    results: dict[str, bool] = record.get("results", {})
    failed = [name for name, passed in results.items() if not passed]
    if failed:
        return [Refusal("gate record", f"these gates failed in the record: {failed}")]
    missing = [name for name, _command in gates if name not in results]
    if missing:
        return [Refusal("gate record", f"the record has no result for: {missing}")]
    written_at = float(record.get("written_at", 0))
    age = (time.time() if now is None else now) - written_at
    if age > RECORD_MAX_AGE_SECONDS:
        return [
            Refusal(
                "gate record",
                f"the record is {int(age // 60)} minutes old, over the "
                f"{RECORD_MAX_AGE_SECONDS // 60} minute limit; run the gates again",
            )
        ]
    return []


def check_record(
    record: dict[str, Any] | None,
    *,
    head: str,
    gates: Sequence[tuple[str, tuple[str, ...]]],
    now: float | None = None,
) -> list[Refusal]:
    """A record is only worth reusing when it is this commit, this gate list, and recent."""
    refusals = _identity_refusals(record, head=head, gates=gates)
    if refusals or record is None:
        return refusals
    return _result_refusals(record, gates=gates, now=now)


def check_tag(version: str, *, existing: str) -> list[Refusal]:
    """A tag that exists is never moved and never re-created."""
    if existing.strip():
        return [Refusal("tag", f"v{version} already exists; a released tag is never re-created")]
    return []


def check_gates(
    runner: Runner, gates: Sequence[tuple[str, tuple[str, ...]]] = GATES
) -> list[Refusal]:
    refusals: list[Refusal] = []
    for name, command in gates:
        if runner(command) != 0:
            refusals.append(Refusal(name, f"`{' '.join(command)}` failed on this tree"))
    return refusals


def run_gates(
    runner: Runner,
    gates: Sequence[tuple[str, tuple[str, ...]]] = GATES,
    *,
    head: str = "",
    now: float | None = None,
    record_path: Path | None = None,
) -> list[Refusal]:
    """Run every gate, record what passed against this commit, and report the failures.

    The suite runs as several calls so a single slow call cannot run the whole gate past the
    time a tool gives it; the files, the coverage data and the threshold are the same. Every
    gate's result is written to the record even when one of them fails, so the record never
    claims a gate nobody ran.
    """
    refusals: list[Refusal] = []
    results: dict[str, bool] = {}
    for name, command in gates:
        if name == "tests":
            # Start from no coverage data: parts append to one file, and a leftover file from
            # an earlier run would count its lines towards this tree's number.
            runner(("uv", "run", "coverage", "erase"))
            passed = True
            for part in test_part_commands():
                if runner(part) != 0:
                    passed = False
            results[name] = passed
            if not passed:
                refusals.append(Refusal(name, "`uv run pytest` failed on this tree (run in parts)"))
            continue
        passed = runner(command) == 0
        results[name] = passed
        if not passed:
            refusals.append(Refusal(name, f"`{' '.join(command)}` failed on this tree"))
    write_record(head=head, gates=gates, results=results, now=now, path=record_path)
    return refusals


def release(  # noqa: PLR0913 - every keyword is a seam a test drives
    version: str,
    *,
    runner: Runner = shell_runner,
    git_output: Callable[[Sequence[str]], str] = output_runner,
    dry_run: bool = False,
    gates: Sequence[tuple[str, tuple[str, ...]]] = GATES,
    reuse_gates: bool = False,
    now: float | None = None,
    record_path: Path | None = None,
) -> list[Refusal]:
    """Run every check, and tag only when all of them pass.

    Returns the refusals, which is empty when the tag was made (or would be, under
    ``--dry-run``).
    """
    refusals = check_tree(
        version,
        problems=tree_problems(runner, git_output),
        package=package_version(),
        changelog=changelog_version(),
    )
    refusals += check_tag(version, existing=git_output(("git", "tag", "--list", f"v{version}")))
    if refusals:
        return refusals
    head = git_output(("git", "rev-parse", "HEAD")).strip()
    if reuse_gates:
        refusals = check_record(read_record(record_path), head=head, gates=gates, now=now)
        if refusals:
            return refusals
    else:
        refusals = run_gates(runner, gates, head=head, now=now, record_path=record_path)
        if refusals or dry_run:
            return refusals
    # The tagging phase trusts the record only while HEAD is still the commit it was written
    # for: a commit made between the gates and the tag would otherwise take a tag it never
    # earned, which is the one mistake a tag cannot recover from.
    refusals = check_record(
        read_record(record_path),
        head=git_output(("git", "rev-parse", "HEAD")).strip(),
        gates=gates,
        now=now,
    )
    if refusals:
        return refusals
    message = f"Leasewright {version}"
    if runner(("git", "tag", "-a", f"v{version}", "-m", message)) != 0:
        return [Refusal("tag", f"git refused to create v{version}")]
    return write_bundle(runner)


def write_bundle(runner: Runner = shell_runner) -> list[Refusal]:
    """Write the whole history to one file, after the tag exists.

    A tag says this tree is the version it claims; the bundle says the same about the history
    behind it, which is what an outside measurement needs. It runs after the tag because a
    bundle of a tree that failed a gate is worth nothing.
    """
    command = ("git", "bundle", "create", str(BUNDLE), "--all")
    if runner(command) != 0:
        return [
            Refusal(
                "bundle",
                f"the tag exists but `{' '.join(command)}` failed; the tag is not retracted, "
                "run the bundle by hand and report it",
            )
        ]
    return []


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Tag a release, after every gate passes.")
    parser.add_argument("version", help="The version to release, e.g. 0.10.0")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run every check and stop before the tag.",
    )
    parser.add_argument(
        "--reuse-gates",
        action="store_true",
        help="Trust the gate record, if it is this commit, this gate list, and under 30 minutes.",
    )
    args = parser.parse_args(argv)
    refusals = release(args.version, dry_run=args.dry_run, reuse_gates=args.reuse_gates)
    if refusals:
        for refusal in refusals:
            print(f"refused - {refusal}", file=sys.stderr)
        return 1
    if args.dry_run:
        print(f"dry run: every check passed for {args.version}; no tag made")
    else:
        print(f"tagged v{args.version}")
        print(f"bundle: {BUNDLE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
