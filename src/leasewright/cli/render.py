"""Output formatting. Renderers format only; they never derive a value."""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import asdict, is_dataclass
from datetime import date as date_type
from typing import Any

from leasewright.money import format_cents


def money(cents: int) -> str:
    return format_cents(cents)


def table(headers: Sequence[str], rows: Iterable[Sequence[str]]) -> str:
    """Render a fixed-width table with the headers underlined.

    An empty listing renders as an empty string, not as a bare header: every
    caller already supplies the sentence to print when there is nothing, and a
    header with no rows under it tells a reader nothing.
    """
    materialised = [list(row) for row in rows]
    if not materialised:
        return ""
    body = [list(headers), *materialised]
    widths = [max(len(row[index]) for row in body) for index in range(len(headers))]
    lines = []
    for position, row in enumerate(body):
        cells = "  ".join(value.ljust(widths[index]) for index, value in enumerate(row))
        lines.append(cells.rstrip())
        if position == 0:
            lines.append("  ".join("-" * width for width in widths))
    return "\n".join(lines)


def as_json(payload: Any) -> str:
    """Stable JSON: sorted keys, two-space indent, no NaN."""
    return json.dumps(payload, indent=2, sort_keys=True, default=str)


def key_values(pairs: Sequence[tuple[str, str]]) -> str:
    """A label/value block for a single record."""
    width = max(len(label) for label, _ in pairs)
    return "\n".join(f"{label.ljust(width)}  {value}" for label, value in pairs)


def to_payload(value: Any) -> Any:
    """Turn a model, list of models or mapping into JSON-ready primitives."""
    if is_dataclass(value) and not isinstance(value, type):
        return {key: to_payload(item) for key, item in asdict(value).items()}
    if isinstance(value, dict):
        return {str(key): to_payload(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_payload(item) for item in value]
    if isinstance(value, date_type):
        return value.isoformat()
    if isinstance(value, str | int | float | bool) or value is None:
        return value
    return str(value)


def choose(json_mode: bool, payload: Any, text: str) -> str:
    """Pick the JSON body or the human text for one command result.

    Human text is left-trimmed of blank lines so a command that appends a summary
    to an empty table does not open its answer with an empty line.
    """
    return as_json(to_payload(payload)) if json_mode else text.lstrip("\n")


def section(*parts: str) -> str:
    """Join the parts of one answer with a blank line, skipping the empty ones.

    A report is a table plus a summary line, and the summary must not open the
    answer with a blank line when the table had no rows.
    """
    return "\n\n".join(part for part in parts if part)


def listing(
    json_mode: bool,
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    *,
    empty: str = "nothing to show",
    payload: Any = None,
) -> str:
    """Answer with a listing: the rows as a table, or the payload as JSON.

    Every list command was building a table and then choosing between it and the
    JSON body, with its own empty message. That decision lives here now, so a new
    command cannot answer an empty listing with a blank screen.
    """
    body = table(headers, rows) if rows else empty
    return choose(json_mode, rows if payload is None else payload, body)


def money_column(cents: int) -> str:
    """Money for a table cell: no currency suffix, two decimals, aligned."""
    return format_cents(cents)
