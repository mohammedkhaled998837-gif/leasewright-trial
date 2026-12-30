"""The audit log read as a window: what changed, who changed it, and which actions ran."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import audit_trail_csv
from leasewright.service.audit_trail import AuditTrailService

DAY = click.DateTime(formats=["%Y-%m-%d"])


@report_group.command("audit-trail")
@click.option("--from", "from_date", required=True, type=DAY, help="First day of the window.")
@click.option("--to", "to_date", required=True, type=DAY, help="Last day of the window.")
@click.option("--actor", default=None, help="Only the changes one person made.")
@click.option("--entity", default=None, help="Only the changes to one kind of record.")
@click.option("--action", default=None, help="Only one action, such as lease.charge.end.")
@click.option("--by-action", "by_action", is_flag=True, help="Add the window up by action.")
@csv_option("Write the same entries to a spreadsheet instead of printing them.")
@pass_app
def report_audit_trail(
    app: AppContext,
    from_date: datetime,
    to_date: datetime,
    actor: str | None,
    entity: str | None,
    action: str | None,
    by_action: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """What changed in the window, who changed it, and which actions were used."""
    service = AuditTrailService(app.database, app.audit)
    entries = service.entries(
        from_date=from_date.date(),
        to_date=to_date.date(),
        actor=actor,
        entity=entity,
        action=action,
    )
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, audit_trail_csv(entries), unit="entries")
    count, actors, days = service.totals(entries)
    if by_action:
        totals = service.by_action(entries)
        body = table(
            ["action", "entries", "people"],
            [[total.action, str(total.entries), str(total.actors)] for total in totals],
        )
        if totals:
            body = section(body, f"{count} change(s)  {actors} person(s)  {days} day(s)")
        return EXIT_ANSWERED, choose(
            app.json_mode,
            {"actions": [asdict(total) for total in totals], "entries": count},
            body or "nothing changed in this window",
        )
    body = table(
        ["when", "who", "action", "record", "id"],
        [
            [
                entry.occurred_at,
                entry.actor,
                entry.action,
                entry.entity,
                entry.entity_id,
            ]
            for entry in entries
        ],
    )
    if entries:
        body = section(body, f"{count} change(s)  {actors} person(s)  {days} day(s)")
    payload = {"entries": [asdict(entry) for entry in entries], "count": count}
    return EXIT_ANSWERED, choose(app.json_mode, payload, body or "nothing changed in this window")


GROUPS = ()
