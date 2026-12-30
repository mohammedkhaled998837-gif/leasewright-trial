"""The documentation is executable: every documented command must exist and run.

Two guards. The README walkthrough is executed end to end against a fresh
database, so a documented example that no longer works fails the build. And every
command path in the reference is resolved against the real parser, so a renamed
or removed command cannot linger in the docs.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import click
import pytest
from click.testing import CliRunner

from leasewright.cli import main

REPO_ROOT = Path(__file__).resolve().parent.parent
DOCS = [REPO_ROOT / "README.md", *(REPO_ROOT / "docs").glob("*.md")]
COMMAND_LINE = re.compile(r"^leasewright\s", re.MULTILINE)
PLACEHOLDER = re.compile(r"^[A-Z][A-Z_]+$")


def fenced_blocks(text: str) -> list[list[str]]:
    blocks: list[list[str]] = []
    current: list[str] | None = None
    for line in text.splitlines():
        if line.startswith("```"):
            if current is None:
                current = []
            else:
                blocks.append(current)
                current = None
            continue
        if current is not None:
            current.append(line)
    return blocks


def command_lines(text: str) -> list[str]:
    return [
        line.strip()
        for block in fenced_blocks(text)
        for line in block
        if COMMAND_LINE.match(line.strip())
    ]


def command_path(line: str) -> list[str]:
    """The command path from a documented line, stopping at the first option or placeholder."""
    tokens = shlex.split(line)[1:]
    path: list[str] = []
    for token in tokens:
        if token.startswith(("-", "[")) or PLACEHOLDER.match(token):
            break
        path.append(token)
    return path


def test_the_readme_walkthrough_runs(tmp_path: Path) -> None:
    lines = command_lines((REPO_ROOT / "README.md").read_text(encoding="utf-8"))
    assert len(lines) >= 10, "the README walkthrough should stay a real walkthrough"
    database = (tmp_path / "walkthrough.db").as_posix()
    environment = {**os.environ, "LEASEWRIGHT_ACTOR": "docs"}
    # The program installed beside this interpreter, whether or not that folder is on PATH.
    beside = os.pathsep.join([str(Path(sys.executable).parent), os.environ.get("PATH", "")])
    program = shutil.which("leasewright", path=beside)
    assert program, "leasewright is not installed"
    for line in lines:
        command = [program, *shlex.split(line.replace("demo.db", database))[1:]]
        result = subprocess.run(
            command, capture_output=True, text=True, env=environment, check=False
        )
        assert result.returncode == 0, f"{line}\n{result.stdout}\n{result.stderr}"


def test_every_documented_command_exists() -> None:
    missing: list[str] = []
    for document in DOCS:
        for line in command_lines(document.read_text(encoding="utf-8")):
            path = command_path(line)
            if not path:
                continue
            node: click.Command = main
            for part in path:
                children = getattr(node, "commands", {})
                if part not in children:
                    missing.append(f"{document.name}: {part} in {line}")
                    break
                node = children[part]
    assert missing == []


def test_every_top_level_group_is_documented() -> None:
    reference = (REPO_ROOT / "docs" / "COMMANDS.md").read_text(encoding="utf-8")
    documented = {command_path(line)[0] for line in command_lines(reference) if command_path(line)}
    assert set(main.commands) <= documented


@pytest.mark.parametrize("document", DOCS, ids=lambda path: path.name)
def test_documents_do_not_reference_missing_files(document: Path) -> None:
    text = document.read_text(encoding="utf-8")
    for target in re.findall(r"\]\((?!https?://)([^)#]+)\)", text):
        assert (REPO_ROOT / target).exists(), f"{document.name} links to a missing {target}"


def test_json_error_body_is_documented_shape(tmp_path: Path) -> None:
    result = CliRunner().invoke(
        main, ["--db", str(tmp_path / "x.db"), "--json", "property", "show", "NOPE"]
    )
    assert result.exit_code == 2
    assert '"code": "E_NOT_FOUND"' in result.output
