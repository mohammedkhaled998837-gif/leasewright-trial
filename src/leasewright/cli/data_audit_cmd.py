"""The lease file read against itself: the rows that will cost money later."""

from __future__ import annotations

from dataclasses import asdict

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import data_audit_csv
from leasewright.service.data_audit import DataAuditService


@report_group.command("data-audit")
@AS_OF_OPTION
@PROPERTY_OPTION
@click.option("--high-only", is_flag=True, help="Only the findings that cost money on an invoice.")
@csv_option("Write the same findings to a spreadsheet instead of printing them.")
@pass_app
def report_data_audit(
    app: AppContext,
    as_of: object,
    property_code: str | None,
    high_only: bool,
    csv_path: str | None,
) -> tuple[int, str]:
    """Contradictions in the lease file that no other report would show."""
    service = DataAuditService(app.database, app.audit)
    rows = service.findings(as_of=app.day_of(as_of), property_code=property_code)  # type: ignore[arg-type]
    if high_only:
        rows = [row for row in rows if row.is_high]
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, data_audit_csv(rows), unit="findings")
    count, high = service.totals(rows)
    body = table(
        ["code", "lease", "tenant", "property", "what is wrong"],
        [
            [
                row.code,
                row.lease_code,
                row.tenant,
                row.property_code,
                row.detail,
            ]
            for row in rows
        ],
    )
    if rows:
        body = section(body, f"{count} finding(s)  {high} of them cost money on an invoice")
    payload = {
        "findings": [{**asdict(row), "is_high": row.is_high} for row in rows],
        "high": high,
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, body or "the lease file reads clean")


GROUPS = ()
