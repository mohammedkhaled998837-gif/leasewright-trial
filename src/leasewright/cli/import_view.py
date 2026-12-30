"""One answer for every CSV import: what landed, what was refused, and why.

Two imports (leases and recurring charges) were printing the same table and raising
the same partial result. The shape lives here so a third import cannot invent a
different one, and so the refused rows are always named with their row number.
"""

from __future__ import annotations

from collections.abc import Callable

import click

from leasewright.cli import EXIT_ANSWERED, AppContext
from leasewright.cli.render import choose, table
from leasewright.errors import PartialResult
from leasewright.io.importer import ImportOutcome


def run_import(
    app: AppContext,
    source: str,
    importer: Callable[..., ImportOutcome],
    *,
    noun: str,
) -> tuple[int, str]:
    """Read the file, run the importer over it, and answer in the one import shape."""
    from pathlib import Path

    outcome = importer(
        app.database,
        app.audit,
        Path(source).read_text(encoding="utf-8"),
        **app.stamp_kwargs(),
    )
    return import_answer(app, outcome, noun=noun)


def import_answer(app: AppContext, outcome: ImportOutcome, *, noun: str) -> tuple[int, str]:
    """Report an import, raising the partial result when any row was refused."""
    text = table(["created"], [[item] for item in outcome.applied]) or "nothing created"
    if outcome.failures:
        text += "\n\nrefused:\n" + table(
            ["row", "code", "message"],
            [[str(item["row"]), item["code"], item["message"]] for item in outcome.failures],
        )
    output = choose(
        app.json_mode,
        {"applied": outcome.applied, "failures": outcome.failures},
        text,
    )
    if outcome.failures:
        if not app.json_mode:
            # The exit status alone does not say which rows failed, so the table
            # is printed before the failure is raised.
            click.echo(text)
        raise PartialResult(
            f"{len(outcome.applied)} {noun}(s) created, {outcome.refused} refused",
            applied=len(outcome.applied),
            refused=outcome.refused,
            failures=list(outcome.failures),
        )
    return EXIT_ANSWERED, output
