"""Commands for statements and dunning: what is owed, and who has been chased."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import click

from leasewright.calendar_math import Period
from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.answer import answer_table
from leasewright.cli.options import LEASE_REQUIRED_OPTION, csv_option
from leasewright.cli.render import choose, key_values, table
from leasewright.cli.report_cmd import write_sheet_answer
from leasewright.cli.statement_view import statement_text
from leasewright.domain.dunning import DEFAULT_LADDER, Ladder
from leasewright.io.exports import dunning_steps_csv
from leasewright.service.letters import LetterService
from leasewright.service.statements import StatementService
from leasewright.store.billing import InvoiceStore
from leasewright.store.dunning import DunningStore


def _ladder(path: str | None) -> Ladder:
    """The ladder to work from: the manager's policy file, or the default."""
    if path is None:
        return DEFAULT_LADDER
    return Ladder.from_text(Path(path).read_text(encoding="utf-8"), source=path)


@click.group()
def dunning_group() -> None:
    """Chase overdue invoices on a documented ladder."""


@dunning_group.command("assess")
@click.option("--as-of", "as_of", default=None, type=click.DateTime(formats=["%Y-%m-%d"]))
@click.option("--ladder", "ladder_path", default=None, type=click.Path(exists=True, dir_okay=False))
@pass_app
def dunning_assess(
    app: AppContext, as_of: datetime | None, ladder_path: str | None
) -> tuple[int, str]:
    """Every overdue invoice with the reminder it has earned."""
    target = app.day_of(as_of)
    store = DunningStore(app.database, app.audit, ladder=_ladder(ladder_path))
    rows = store.assess_portfolio(today=target)
    return answer_table(
        app,
        ["invoice", "lease", "days late", "recorded", "earned", "label", "action"],
        [
            [
                row.number,
                str(row.lease_id),
                str(row.days_past_due),
                str(row.recorded_level),
                str(row.earned_level),
                row.label,
                "send" if row.needs_action else "-",
            ]
            for row in rows
        ],
        payload=rows,
        empty="nothing overdue",
    )


@dunning_group.command("record")
@click.argument("invoice_number")
@click.option("--level", required=True, type=click.IntRange(min=1))
@click.option("--on", "sent_on", required=True, type=click.DateTime(formats=["%Y-%m-%d"]))
@click.option("--note", default=None)
@pass_app
def dunning_record(
    app: AppContext, invoice_number: str, level: int, sent_on: datetime, note: str | None
) -> tuple[int, str]:
    """Record that a reminder went out."""
    invoice = InvoiceStore(app.database, app.audit).by_number(invoice_number)
    event = DunningStore(app.database, app.audit).record(
        **app.stamp_kwargs(),
        invoice_id=invoice.id,
        level=level,
        sent_on=sent_on.date(),
        note=note,
    )
    text = key_values(
        [
            ("invoice", invoice_number),
            ("level", str(event.level)),
            ("label", event.label),
            ("sent on", event.sent_on.isoformat()),
        ]
    )
    return EXIT_ANSWERED, choose(app.json_mode, event, text)


@dunning_group.command("letter")
@click.argument("invoice_number")
@click.option("--level", required=True, type=click.IntRange(min=1))
@click.option("--as-of", "as_of", default=None, type=click.DateTime(formats=["%Y-%m-%d"]))
@click.option("--ladder", "ladder_path", default=None, type=click.Path(exists=True, dir_okay=False))
@pass_app
def dunning_letter(
    app: AppContext,
    invoice_number: str,
    level: int,
    as_of: datetime | None,
    ladder_path: str | None,
) -> tuple[int, str]:
    """Render the reminder letter for one invoice at one level."""
    target = app.day_of(as_of)
    notice = LetterService(app.database, app.audit).build(
        invoice_number=invoice_number,
        level=level,
        as_of=target,
        ladder=_ladder(ladder_path),
    )
    return EXIT_ANSWERED, choose(app.json_mode, notice, notice.body)


@dunning_group.command("ladder")
@click.option("--ladder", "ladder_path", default=None, type=click.Path(exists=True, dir_okay=False))
@csv_option("Write the same ladder to a spreadsheet instead of printing it.")
@pass_app
def dunning_ladder(
    app: AppContext, ladder_path: str | None, csv_path: str | None
) -> tuple[int, str]:
    """Show the collection ladder in force, and refuse a malformed one.

    Run this before a chase: it is the cheapest way to find out that the policy
    file a manager edited no longer numbers its steps in order.
    """
    ladder = _ladder(ladder_path)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, dunning_steps_csv(ladder.steps), unit="steps")
    text = table(
        ["level", "days late", "label"],
        [[str(step.level), str(step.days_past_due), step.label] for step in ladder.steps],
    )
    payload = {
        "source": ladder_path or "default",
        "steps": [
            {"level": step.level, "days_past_due": step.days_past_due, "label": step.label}
            for step in ladder.steps
        ],
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, text)


@dunning_group.command("history")
@click.argument("invoice_number")
@pass_app
def dunning_history(app: AppContext, invoice_number: str) -> tuple[int, str]:
    """Every reminder recorded against one invoice."""
    invoice = InvoiceStore(app.database, app.audit).by_number(invoice_number)
    events = DunningStore(app.database, app.audit).for_invoice(invoice.id)
    return answer_table(
        app,
        ["level", "label", "sent on", "note"],
        [
            [str(event.level), event.label, event.sent_on.isoformat(), event.note or "-"]
            for event in events
        ],
        payload=events,
        empty="no reminders yet",
    )


@dunning_group.command("statement")
@LEASE_REQUIRED_OPTION
@click.option("--from", "period_start", required=True, type=click.DateTime(formats=["%Y-%m-%d"]))
@click.option("--to", "period_end", required=True, type=click.DateTime(formats=["%Y-%m-%d"]))
@pass_app
def dunning_statement(
    app: AppContext, lease_code: str, period_start: datetime, period_end: datetime
) -> tuple[int, str]:
    """Print a lease statement for a date range."""
    statement = StatementService(app.database, app.audit).build(
        lease_code=lease_code,
        period=Period(period_start.date(), period_end.date()),
    )
    return EXIT_ANSWERED, choose(app.json_mode, statement, statement_text(statement))


GROUPS = (dunning_group,)
