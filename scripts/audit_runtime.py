"""Audit the dependencies a user actually installs, not the tools used to build them.

`pip-audit` against the whole lockfile reports on pytest, ruff and pip-audit's own dependency
tree - packages that never reach a user of this package and whose advisories cannot be fixed by
changing this repository. That turns the audit permanently red for a reason the product does not
have, and a permanently red gate is a habit rather than a finding.

So the audit asks about the runtime set: the dependencies the wheel declares, exported from the
lockfile with `--no-dev`, pinned exactly. Anything a user installs is in it; nothing else is.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def runtime_requirements() -> str:
    """The exact, locked runtime dependency set, as a requirements file body."""
    result = subprocess.run(
        [
            "uv",
            "export",
            "--locked",
            "--no-dev",
            "--no-emit-project",
            "--format",
            "requirements-txt",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


def main() -> int:
    requirements = runtime_requirements()
    if not requirements.strip():  # pragma: no cover - a package with no runtime deps
        print("no runtime dependencies to audit")
        return 0
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "runtime-requirements.txt"
        path.write_text(requirements, encoding="utf-8")
        audited = subprocess.run(
            [
                sys.executable,
                "-m",
                "pip_audit",
                "--strict",
                "--no-deps",
                "--disable-pip",
                "--requirement",
                str(path),
            ],
            cwd=REPO_ROOT,
            check=False,
        )
    return audited.returncode


if __name__ == "__main__":
    sys.exit(main())
