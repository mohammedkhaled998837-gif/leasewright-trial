"""Install the project from scratch and run the suite, the way a stranger would.

A suite that passes on the machine that has been running it all week says nothing about the
project: an optional dependency, a stray file, or an import that only resolves because of an
editable install in the working environment can all hide a repository that does not install.
This builds a virtual environment that has never seen the project, installs the package with
its extras into it, and runs the whole suite with that interpreter.

It is a CI-only gate: it needs the network to install, so it blocks the build and never the tag
by itself - the tag's own record is written by `scripts/release.py`, which refuses a tree whose
gates did not run.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def run(command: list[str]) -> int:
    print("$", " ".join(command), flush=True)
    return subprocess.run(command, cwd=REPO_ROOT, check=False).returncode


def main() -> int:
    home = Path(tempfile.mkdtemp(prefix="leasewright-clean-"))
    venv = home / "venv"
    try:
        if run([sys.executable, "-m", "venv", str(venv)]) != 0:
            return 1
        python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        if run([str(python), "-m", "pip", "install", "--quiet", "--upgrade", "pip"]) != 0:
            return 1
        if run([str(python), "-m", "pip", "install", "--quiet", "-e", ".[dev]"]) != 0:
            return 1
        return run([str(python), "-m", "pytest", "-q"])
    finally:
        shutil.rmtree(home, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
