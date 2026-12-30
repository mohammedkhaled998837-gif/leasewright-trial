"""Helpers that keep identifiers out of SQL text.

Values are always bound parameters. Where a caller legitimately chooses a
column — an ``ORDER BY``, a report grouping — the name goes through a closed
allowlist here and anything else raises, so a column name can never carry SQL.
"""

from __future__ import annotations

import json
from collections.abc import Iterable

from leasewright.errors import UnusableInput


def checked_column(name: str, allowed: Iterable[str], *, field: str = "column") -> str:
    """Return ``name`` when it is on the allowlist, otherwise refuse it."""
    permitted = tuple(allowed)
    if name not in permitted:
        raise UnusableInput(
            f"{field} must be one of: {', '.join(permitted)}", field=field, value=name
        )
    return name


def in_list_parameter(values: Iterable[object]) -> str:
    """Render an IN-list as one JSON parameter for ``json_each``.

    Binding a list as JSON keeps the statement text constant no matter how many
    ids the caller passes, which is what stops query-per-row loops from being
    tempting.
    """
    return json.dumps(list(values))


def like_pattern(text: str) -> str:
    """Escape LIKE wildcards so a search for ``%`` matches a literal percent."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"
