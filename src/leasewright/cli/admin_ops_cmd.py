"""What the install has done, and what has gone wrong: two commands an operator reads.

`admin metrics` reads the counters the work itself bumps, in a table or in the text
format a scraper expects. `admin errors` reads the journal an unexpected crash writes to,
which is also what the nightly health check looks at.
"""

from __future__ import annotations

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.admin_cmd import admin_group
from leasewright.cli.answer import answer_table
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, key_values, table
from leasewright.cli.report_cmd import write_sheet_answer
from leasewright.error_journal import ErrorJournal
from leasewright.io.exports import cpi_readings_csv
from leasewright.metrics import Counters
from leasewright.store.cpi import CpiStore


@admin_group.command("metrics")
@click.option(
    "--format",
    "output_format",
    type=click.Choice(["table", "prometheus"]),
    default="table",
    show_default=True,
)
@pass_app
def admin_metrics(app: AppContext, output_format: str) -> tuple[int, str]:
    """Every counter the install keeps, as a table or as Prometheus text."""
    counters = Counters(app.database, app.audit)
    if output_format == "prometheus":
        return EXIT_ANSWERED, choose(app.json_mode, counters.all(), counters.exposition())
    values = counters.all()
    text = table(
        ["counter", "value", "updated"],
        [[item.name, str(item.value), item.updated_at] for item in values],
    )
    return EXIT_ANSWERED, choose(app.json_mode, values, text or "no counter has moved yet")


@admin_group.command("errors")
@click.option("--limit", default=20, show_default=True, type=click.IntRange(1, 200))
@pass_app
def admin_errors(app: AppContext, limit: int) -> tuple[int, str]:
    """The unexpected errors the install recorded, newest first."""
    entries = ErrorJournal(app.database, app.audit).recent(limit=limit)
    return answer_table(
        app,
        ["when", "command", "code", "message"],
        [
            [entry.occurred_at, entry.command, entry.error_code, entry.message[:80]]
            for entry in entries
        ],
        payload=entries,
        empty="no unexpected error has been recorded",
    )


@admin_group.group("cpi")
def cpi_group() -> None:
    """The published index changes a CPI escalation is billed from."""


@cpi_group.command("record")
@click.option("--effective", required=True, type=click.DateTime(formats=["%Y-%m-%d"]))
@click.option(
    "--change-bp",
    required=True,
    type=click.IntRange(-10_000, 10_000),
    help="The published change, in basis points, so 3.4% is 340.",
)
@click.option("--source", default=None, help="Where the number came from.")
@click.option(
    "--replace",
    is_flag=True,
    help="Correct a reading already recorded for this date.",
)
@pass_app
def cpi_record(
    app: AppContext, effective: object, change_bp: int, source: str | None, replace: bool
) -> tuple[int, str]:
    """Record the index change that applies from a date.

    Recording the same change twice is the same reading, so a repeated job is harmless; a
    different number for a date that already has one needs --replace, because revising a
    published figure is a decision, not a retry.
    """
    reading = CpiStore(app.database, app.audit).record(
        effective=effective.date(),  # type: ignore[attr-defined]
        change_bp=change_bp,
        source=source,
        replace=replace,
        **app.stamp_kwargs(),
    )
    text = key_values(
        [
            ("effective", reading.effective.isoformat()),
            ("change", f"{reading.change_bp / 100:.2f}%"),
            ("source", reading.source or ""),
        ]
    )
    return EXIT_ANSWERED, choose(app.json_mode, reading, text)


@cpi_group.command("list")
@csv_option("Write the same readings to a spreadsheet instead of printing them.")
@pass_app
def cpi_list(app: AppContext, csv_path: str | None) -> tuple[int, str]:
    """Every reading on file, oldest first."""
    readings = CpiStore(app.database, app.audit).all()
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, cpi_readings_csv(readings), unit="readings")
    return answer_table(
        app,
        ["effective", "change", "source"],
        [
            [item.effective.isoformat(), f"{item.change_bp / 100:.2f}%", item.source or ""]
            for item in readings
        ],
        payload=readings,
        empty="no CPI reading is on file",
    )
