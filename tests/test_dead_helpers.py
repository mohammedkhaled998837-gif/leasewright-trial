"""No private helper in the tree is left with nothing calling it.

A `_name` function is private by convention, so nothing outside the package is expected to
call it. When nothing inside calls it either, it is dead code that still has to be read,
reviewed and kept working by every later change. Measured with an AST walk over `src` and
`tests`, counting the name wherever it appears.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _python_files() -> list[Path]:
    return [
        path
        for path in REPO_ROOT.rglob("*.py")
        if ".venv" not in path.parts and "build" not in path.parts
    ]


def _private_definitions(tree: ast.AST) -> list[str]:
    return [
        node.name
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name.startswith("_")
        and not node.name.startswith("__")
    ]


def test_every_private_helper_has_a_caller() -> None:
    texts = {path: path.read_text(encoding="utf-8") for path in _python_files()}
    unused: list[str] = []
    for path, text in texts.items():
        for name in _private_definitions(ast.parse(text)):
            hits = sum(
                len(re.findall(rf"\b{re.escape(name)}\b", other)) for other in texts.values()
            )
            if hits <= 1:
                unused.append(f"{path.relative_to(REPO_ROOT)}: {name}")
    assert unused == [], f"private helpers with no caller: {unused}"
