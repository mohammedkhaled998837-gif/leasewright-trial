"""Lease options: the renewal, termination and purchase rights on a lease.

Escalations and recurring charges stay in :mod:`lease_terms_cmd`; the option commands are their
own module because the terms module had reached 456 lines, and a command module that keeps
collecting commands is how a file gets there.
"""

from __future__ import annotations

from datetime import datetime

import click

from leasewright.calendar_math import Period
from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.answer import answer_table
from leasewright.cli.lease_terms_cmd import option_group
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, key_values
from leasewright.cli.report_cmd import write_sheet_answer
from leasewright.io.exports import options_csv
from leasewright.models.enums import OptionKind
from leasewright.store.options import OptionStore


@option_group.command("add")
@click.argument("lease_code")
@click.option("--kind", required=True, type=click.Choice([member.value for member in OptionKind]))
@click.option("--from", "window_start", required=True, type=click.DateTime(formats=["%Y-%m-%d"]))
@click.option("--to", "window_end", required=True, type=click.DateTime(formats=["%Y-%m-%d"]))
@click.option("--notice-days", default=0, show_default=True, type=click.IntRange(min=0))
@pass_app
def option_add(
    app: AppContext,
    lease_code: str,
    kind: str,
    window_start: datetime,
    window_end: datetime,
    notice_days: int,
) -> tuple[int, str]:
    """Attach an option window to a lease."""

    lease = app.lease(lease_code)
    record = OptionStore(app.database, app.audit).add(
        **app.stamp_kwargs(),
        lease_id=lease.id,
        kind=kind,
        window=Period(window_start.date(), window_end.date()),
        notice_days=notice_days,
    )
    text = key_values(
        [
            ("option", str(record.id)),
            ("lease", lease_code),
            ("kind", record.kind.value),
            ("window", f"{record.window_start} to {record.window_end}"),
            ("notice days", str(record.notice_days)),
            ("decide by", record.as_option().notice_deadline.isoformat()),
        ]
    )
    return EXIT_ANSWERED, choose(app.json_mode, record, text)


@option_group.command("list")
@click.argument("lease_code")
@csv_option("Write the same options to a spreadsheet instead of printing them.")
@pass_app
def option_list(app: AppContext, lease_code: str, csv_path: str | None) -> tuple[int, str]:
    """List a lease's options and where each one stands today."""

    lease = app.lease(lease_code)
    records = OptionStore(app.database, app.audit).for_lease(lease.id)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, options_csv(records, app.today), unit="options")
    return answer_table(
        app,
        ["id", "kind", "window", "decide by", "state today"],
        [
            [
                str(record.id),
                record.kind.value,
                f"{record.window_start} to {record.window_end}",
                record.as_option().notice_deadline.isoformat(),
                record.as_option().state_on(app.today).value,
            ]
            for record in records
        ],
        payload=records,
        empty="no options",
    )


@option_group.command("exercise")
@click.argument("option_id", type=int)
@click.option("--on", "on", required=True, type=click.DateTime(formats=["%Y-%m-%d"]))
@pass_app
def option_exercise(app: AppContext, option_id: int, on: datetime) -> tuple[int, str]:
    """Record that the tenant exercised the option."""

    record = OptionStore(app.database, app.audit).exercise(
        option_id, on=on.date(), actor=app.require_actor(), occurred_at=app.stamp()
    )
    text = key_values(
        [
            ("option", str(record.id)),
            ("status", record.status.value),
            ("exercised on", str(record.exercised_on)),
        ]
    )
    return EXIT_ANSWERED, choose(app.json_mode, record, text)


@option_group.command("lapse")
@click.argument("option_id", type=int)
@pass_app
def option_lapse(app: AppContext, option_id: int) -> tuple[int, str]:
    """Mark an option lapsed once its notice deadline has passed."""

    record = OptionStore(app.database, app.audit).lapse(
        option_id, today=app.today, actor=app.require_actor(), occurred_at=app.stamp()
    )
    text = key_values([("option", str(record.id)), ("status", record.status.value)])
    return EXIT_ANSWERED, choose(app.json_mode, record, text)
