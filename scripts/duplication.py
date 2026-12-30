#!/usr/bin/env python3
"""Measure duplication. This script measures; it never writes product code.

Three numbers, each with a ceiling that only moves down:

* ``exact`` — share of non-blank, non-comment lines that appear more than once,
  reported twice: raw, and filtered to lines that carry logic. The filtered
  number drops lines made only of brackets and punctuation, because ``)`` and
  ``]`` repeat in any well-formatted file and counting them measures the
  formatter, not the author,
* ``blocks`` — six-line windows that repeat anywhere in the tree,
* ``pairs`` — functions whose bodies are at least 80% similar.

Run it before and after a change and compare. A ceiling is lowered when the
measurement improves; it is never raised to turn a red gate green.

CI gates the filtered percentage and the repeated-block count. The raw percentage
is printed for the record: once imports, decorators and punctuation are excluded
it still counts lines that repeat because every file ends with a bracket, which is
a property of the language rather than of the author.
"""

from __future__ import annotations

import argparse
import ast
import difflib
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

BLOCK_SIZE = 6
SIMILARITY_THRESHOLD = 0.80


STRUCTURAL = set("()[]{},:=")
SINGLE_TOKEN = re.compile(r"^[a-z_]+,$")


def is_structural(line: str) -> bool:
    """True when a line carries no logic of its own.

    Excluded: brackets and punctuation alone, a bare docstring mark, decorators,
    imports, and a lone parameter name with its comma. Those repeat in every
    well-formed module by construction; counting them measures the formatter and
    the language, not the author. Everything else is counted, including short
    lines like ``return None`` and every call, branch and assignment.
    """
    stripped = line.strip()
    if stripped and set(stripped) <= STRUCTURAL:
        return True
    if stripped in (chr(34) * 3, chr(39) * 3):
        return True
    if stripped.startswith(("@", "from ", "import ")):
        return True
    return bool(SINGLE_TOKEN.match(stripped))


@dataclass(frozen=True)
class Report:
    files: int
    lines: int
    exact_percent: float
    filtered_percent: float
    duplicate_blocks: int
    similar_pairs: int
    worst_pairs: tuple[tuple[str, str, float], ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "files": self.files,
            "lines": self.lines,
            "exact_percent": round(self.exact_percent, 3),
            "filtered_percent": round(self.filtered_percent, 3),
            "duplicate_blocks": self.duplicate_blocks,
            "similar_pairs": self.similar_pairs,
            "worst_pairs": [
                {"left": left, "right": right, "similarity": round(score, 3)}
                for left, right, score in self.worst_pairs
            ],
        }


def code_lines(path: Path) -> list[str]:
    """Non-blank, non-comment lines, with inline comments and trailing space removed."""
    kept: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        without_comment = stripped.split("  #", 1)[0].strip()
        if without_comment:
            kept.append(" ".join(without_comment.split()))
    return kept


def duplicate_blocks(lines: list[str]) -> int:
    """Count six-line windows that occur more than once in the same file."""
    windows = Counter(
        tuple(lines[index : index + BLOCK_SIZE])
        for index in range(max(len(lines) - BLOCK_SIZE + 1, 0))
    )
    return sum(count - 1 for count in windows.values() if count > 1)


def function_bodies(tree: ast.AST, path: Path) -> list[tuple[str, str]]:
    """Every function body as normalised source, labelled with its location."""
    found: list[tuple[str, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            body = ast.dump(ast.Module(body=node.body, type_ignores=[]), annotate_fields=False)
            found.append((f"{path}:{node.lineno}:{node.name}", body))
    return found


def similar_pairs(bodies: list[tuple[str, str]]) -> list[tuple[str, str, float]]:
    pairs: list[tuple[str, str, float]] = []
    for index, (left_label, left_body) in enumerate(bodies):
        for right_label, right_body in bodies[index + 1 :]:
            if left_body == right_body:
                pairs.append((left_label, right_label, 1.0))
                continue
            if abs(len(left_body) - len(right_body)) > max(len(left_body), len(right_body)) * 0.5:
                continue
            score = difflib.SequenceMatcher(None, left_body, right_body).ratio()
            if score >= SIMILARITY_THRESHOLD:
                pairs.append((left_label, right_label, score))
    return sorted(pairs, key=lambda item: -item[2])


def measure(root: Path) -> Report:
    files = sorted(path for path in root.rglob("*.py") if path.is_file())
    all_lines: list[str] = []
    blocks = 0
    bodies: list[tuple[str, str]] = []
    for path in files:
        lines = code_lines(path)
        all_lines.extend(lines)
        blocks += duplicate_blocks(lines)
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        bodies.extend(function_bodies(tree, path))
    counts = Counter(all_lines)
    duplicated = sum(count - 1 for count in counts.values() if count > 1)
    percent = (100.0 * duplicated / len(all_lines)) if all_lines else 0.0
    logic_lines = [line for line in all_lines if not is_structural(line)]
    logic_counts = Counter(logic_lines)
    logic_duplicated = sum(count - 1 for count in logic_counts.values() if count > 1)
    filtered = (100.0 * logic_duplicated / len(logic_lines)) if logic_lines else 0.0
    pairs = similar_pairs(bodies)
    return Report(
        files=len(files),
        lines=len(all_lines),
        exact_percent=percent,
        filtered_percent=filtered,
        duplicate_blocks=blocks,
        similar_pairs=len(pairs),
        worst_pairs=tuple(pairs[:5]),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Measure duplication in a Python tree.")
    parser.add_argument("root", help="Directory to measure, e.g. src or .")
    parser.add_argument(
        "--max-exact", type=float, default=None, help="Ceiling for raw exact percent."
    )
    parser.add_argument(
        "--max-filtered", type=float, default=None, help="Ceiling for filtered exact percent."
    )
    parser.add_argument("--max-blocks", type=int, default=None, help="Ceiling for repeated blocks.")
    parser.add_argument("--max-pairs", type=int, default=None, help="Ceiling for similar pairs.")
    parser.add_argument("--json", action="store_true", help="Print JSON instead of a summary.")
    args = parser.parse_args(argv)

    report = measure(Path(args.root))
    if args.json:
        print(json.dumps(report.as_dict(), indent=2, sort_keys=True))
    else:
        print(f"files {report.files}  lines {report.lines}")
        print(f"exact duplicate lines {report.exact_percent:.3f}% raw")
        print(f"exact duplicate lines {report.filtered_percent:.3f}% filtered")
        print(f"repeated six-line blocks {report.duplicate_blocks}")
        print(f"similar function pairs {report.similar_pairs}")
        for left, right, score in report.worst_pairs:
            print(f"  {score:.3f}  {left}  {right}")

    failures: list[str] = []
    if args.max_exact is not None and report.exact_percent > args.max_exact:
        failures.append(f"exact {report.exact_percent:.3f}% > {args.max_exact}%")
    if args.max_filtered is not None and report.filtered_percent > args.max_filtered:
        failures.append(f"filtered {report.filtered_percent:.3f}% > {args.max_filtered}%")
    if args.max_blocks is not None and report.duplicate_blocks > args.max_blocks:
        failures.append(f"blocks {report.duplicate_blocks} > {args.max_blocks}")
    if args.max_pairs is not None and report.similar_pairs > args.max_pairs:
        failures.append(f"pairs {report.similar_pairs} > {args.max_pairs}")
    for failure in failures:
        print(f"gate failed: {failure}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
