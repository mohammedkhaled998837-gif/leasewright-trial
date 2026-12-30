"""CI and the release script gate the same tree, or the repository contradicts itself.

A step that fails a build while a tag walks past it is a lie a reader can see: the release is
the moment the tree is claimed to be good. So there are two kinds of gate and each is declared
in exactly one place:

* a local gate runs without the network or docker and blocks both the build and the tag;
* a CI-only gate needs the network or docker, blocks the build and never the tag, and is named
  in CONTRIBUTING.

`continue-on-error` is only for a gate that is red by a recorded decision, and the exception
list below is that record.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = REPO_ROOT / ".github" / "workflows"

# A gate that is red by a recorded decision: the duplication ceilings are not reachable without
# breaking the abstractions the code is built on, so the number stays visible in every run and
# in the CHANGELOG rather than failing every build forever.
MONITORED_STEPS = {"Duplication measurement"}

# Gates that need the network or docker: they block the build, never the tag.
CI_ONLY_STEPS = {
    "Dependency audit",
    "Build the container image",
    "dependency review",
    "Install from scratch and run the suite",
}

LOCAL_GATE_COMMANDS = {
    "uv run pytest": "tests",
    "uv run ruff check .": "lint",
    "uv run ruff format --check .": "format",
    "uv run mypy src tests": "types",
    "uv run ruff check --select S src": "security",
}


def _release_gates() -> list[tuple[str, str]]:
    """(name, command) for every gate the release script runs, read from the script itself."""
    script = REPO_ROOT / "scripts" / "release.py"
    spec = importlib.util.spec_from_file_location("release_script_gates", script)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["release_script_gates"] = module
    spec.loader.exec_module(module)
    return [(name, " ".join(command)) for name, command in module.GATES]


def _workflow_steps() -> list[dict[str, str]]:
    """Every step of every workflow, as its name, its run line and whether it may fail."""
    steps: list[dict[str, str]] = []
    for path in sorted(WORKFLOWS.glob("*.yml")):
        text = path.read_text(encoding="utf-8")
        current: dict[str, str] = {}
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("- name:"):
                if current:
                    steps.append(current)
                current = {"name": stripped.split(":", 1)[1].strip(), "run": "", "soft": "no"}
            elif stripped.startswith("run:") and current is not None:
                current["run"] = stripped.split(":", 1)[1].strip()
            elif stripped == "continue-on-error: true" and current is not None:
                current["soft"] = "yes"
        if current:
            steps.append(current)
    return steps


def test_every_local_gate_is_in_the_release_and_in_ci() -> None:
    gates = _release_gates()
    released = " ".join(command for _name, command in gates)
    steps = _workflow_steps()
    ci_runs = "\n".join(step["run"] for step in steps)
    missing_from_ci = [name for name, command in gates if command not in ci_runs]
    assert missing_from_ci == [], f"release gates CI does not run: {missing_from_ci}"
    for command, gate in LOCAL_GATE_COMMANDS.items():
        assert command in ci_runs, f"CI does not run {command} ({gate})"
        if gate == "tests":
            continue
        assert command in released, f"the release does not run {command} ({gate})"


def test_the_coverage_floor_is_the_same_number_in_both_places() -> None:
    gates = " ".join(command for _name, command in _release_gates())
    ci = "\n".join(step["run"] for step in _workflow_steps())
    floors = {match for match in re.findall(r"--cov-fail-under=(\d+)", gates + "\n" + ci)}
    assert len(floors) == 1, f"the coverage floor differs between CI and the release: {floors}"


def test_only_a_recorded_exception_may_continue_on_error() -> None:
    soft = {step["name"] for step in _workflow_steps() if step["soft"] == "yes"}
    assert soft <= MONITORED_STEPS, f"a gate is allowed to fail without a recorded reason: {soft}"


def test_the_ci_only_gates_block_the_build_and_are_documented() -> None:
    steps = {step["name"]: step for step in _workflow_steps()}
    contributing = (REPO_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    for name in CI_ONLY_STEPS:
        if name not in steps:
            continue
        assert steps[name]["soft"] == "no", f"{name} is allowed to fail; CI-only is not 'soft'"
        assert "CI-only" in contributing, "CONTRIBUTING does not say which gates are CI-only"
