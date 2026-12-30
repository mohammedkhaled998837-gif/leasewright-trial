"""Tenants on a running lease with no way to reach them."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import tenant_no_contact_csv
from leasewright.service.tenant_no_contact import TenantNoContactService


@report_group.command("tenant-no-contact")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_tenant_no_contact(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Which running tenants carry neither an email nor a phone number."""
    service = TenantNoContactService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of))
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, tenant_no_contact_csv(rows), unit="leases")
    body = table(
        ["party", "tenant", "lease", "property", "rent"],
        [
            [
                row.party_code,
                row.legal_name,
                row.lease_code,
                row.property_code,
                money_column(row.rent_cents),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.unreachable} of {total.running_leases} running leases have no email and no phone, "
        f"{money_column(total.rent_cents)} a month no letter can reach",
    )
    payload = {"leases": [asdict(row) for row in rows], "total": asdict(total)}
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "every tenant has a contact")
