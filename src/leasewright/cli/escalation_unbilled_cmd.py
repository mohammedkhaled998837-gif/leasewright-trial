"""Escalations whose effective date has passed without an invoice behind them."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import escalation_unbilled_csv
from leasewright.service.escalation_unbilled import EscalationUnbilledService


@report_group.command("escalation-unbilled")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_escalation_unbilled(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Which past rent steps were never billed."""
    service = EscalationUnbilledService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of))
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, escalation_unbilled_csv(rows), unit="steps")
    body = table(
        ["lease", "property", "effective", "kind", "step", "rent", "last invoice", "days behind"],
        [
            [
                row.lease_code,
                row.property_code,
                row.effective_date.isoformat(),
                row.kind,
                f"{row.percent_bp} bp"
                if row.percent_bp is not None
                else money_column(row.amount_cents or 0),
                money_column(row.rent_cents),
                row.last_invoice.isoformat() if row.last_invoice else "never billed",
                str(row.days_overdue),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.unbilled} of {total.past_steps} past rent steps have no invoice on or after them, "
        f"the oldest {total.oldest_days} days behind",
    )
    payload = {"steps": [asdict(row) for row in rows], "total": asdict(total)}
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "every past step is billed")
