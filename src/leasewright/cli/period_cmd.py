"""Closing a month: the point after which nothing may be posted into it."""

from __future__ import annotations

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, key_values, table
from leasewright.cli.report_cmd import write_sheet_answer
from leasewright.io.exports import period_events_csv
from leasewright.store.periods import PeriodStore


@click.group()
def period_group() -> None:
    """Close and reopen the months nobody may post into."""


@period_group.command("close")
@click.option("--month", required=True, help="The month to close, as YYYY-MM.")
@click.option("--note", default=None, help="Why this month is being closed.")
@pass_app
def period_close(app: AppContext, month: str, note: str | None) -> tuple[int, str]:
    """Close a month: every later posting dated inside it is refused."""
    event = PeriodStore(app.database, app.audit).close(**app.stamp_kwargs(), month=month, note=note)
    text = key_values(
        [
            ("month", event.month),
            ("closed by", event.actor),
            ("closed at", event.occurred_at),
            ("note", event.reason or "-"),
        ]
    )
    return EXIT_ANSWERED, choose(app.json_mode, event, text)


@period_group.command("reopen")
@click.option("--month", required=True, help="The month to reopen, as YYYY-MM.")
@click.option("--reason", required=True, help="Why the month is being reopened.")
@pass_app
def period_reopen(app: AppContext, month: str, reason: str) -> tuple[int, str]:
    """Reopen a closed month, recording who did it and why."""
    event = PeriodStore(app.database, app.audit).reopen(
        **app.stamp_kwargs(), month=month, reason=reason
    )
    text = key_values(
        [
            ("month", event.month),
            ("reopened by", event.actor),
            ("reopened at", event.occurred_at),
            ("reason", event.reason or "-"),
        ]
    )
    return EXIT_ANSWERED, choose(app.json_mode, event, text)


@period_group.command("list")
@csv_option("Write the same history to a spreadsheet instead of printing it.")
@pass_app
def period_list(app: AppContext, csv_path: str | None) -> tuple[int, str]:
    """The closed months and the history behind each one."""
    store = PeriodStore(app.database, app.audit)
    closed = store.closed_months()
    events = store.events()
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, period_events_csv(events), unit="months")
    text = table(
        ["month", "state", "by", "at", "reason"],
        [
            [
                event.month,
                event.action,
                event.actor,
                event.occurred_at,
                event.reason or "-",
            ]
            for event in events
        ],
    )
    return EXIT_ANSWERED, choose(
        app.json_mode, {"closed_months": closed, "events": events}, text or "no months closed"
    )


GROUPS = (period_group,)
