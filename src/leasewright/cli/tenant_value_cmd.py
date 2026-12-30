"""What each tenant has been billed since its first invoice.

Its own module rather than another command on `report_cmd`, which is already past the size where the
next report belongs somewhere else.
"""

from __future__ import annotations

from dataclasses import asdict

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import tenant_value_csv
from leasewright.service.tenant_value import TenantValueService


@report_group.command("tenant-value")
@PROPERTY_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_tenant_value(
    app: AppContext,
    property_code: str | None,
    csv_path: str | None,
) -> tuple[int, str]:
    """What each tenant has been billed, over how many months, and what is still open."""
    service = TenantValueService(app.database, app.audit)
    rows, total = service.rows(property_code=property_code)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, tenant_value_csv(rows), unit="tenants")
    body = table(
        ["tenant", "property", "invoices", "months", "billed", "a month", "open"],
        [
            [
                row.tenant,
                row.property_code,
                str(row.invoices),
                str(row.months),
                money_column(row.billed_cents),
                money_column(row.per_month_cents),
                money_column(row.outstanding_cents),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.tenants} tenants have been billed {money_column(total.billed_cents)}, "
        f"{money_column(total.outstanding_cents)} still open",
    )
    payload = {"tenants": [asdict(row) for row in rows], "total": asdict(total)}
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "nothing was billed")


GROUPS = ()
