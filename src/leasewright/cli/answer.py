"""The answer every read command gives: a table, its JSON payload, or a sentence.

A read command prints rows under headers, or hands the same rows to JSON, or says
there is nothing to show. The three answers were spelled out in each command; they
live here once, so the empty message and the JSON shape cannot drift apart.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from leasewright.cli import EXIT_ANSWERED, AppContext
from leasewright.cli.render import choose, section, table


def answer_table(
    app: AppContext,
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    *,
    payload: Any,
    empty: str,
) -> tuple[int, str]:
    """Print ``rows`` under ``headers``, or the payload, or ``empty`` when there are none."""
    text = table(headers, rows)
    return EXIT_ANSWERED, choose(app.json_mode, payload, text or empty)


def answer_section(
    app: AppContext,
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    *,
    payload: Any,
    footer: str,
    empty: str,
) -> tuple[int, str]:
    """Print rows with a total under them, or the payload, or ``empty``.

    The reports that carry a footer (aging, arrears, the tenant ledger, unapplied
    cash) all end the same way; a footer that disagreed with its rows would be a
    reporting bug, so the two are printed together.
    """
    body = table(headers, rows)
    return EXIT_ANSWERED, choose(app.json_mode, payload, section(body, footer) if rows else empty)
