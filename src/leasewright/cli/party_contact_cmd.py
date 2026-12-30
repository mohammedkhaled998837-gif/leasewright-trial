"""Running leases whose tenant has no way to receive a statement."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import party_contact_csv
from leasewright.service.party_contact import PartyContactService


@report_group.command("party-contact")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_party_contact(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Which tenants on running leases have no email, and which have no way at all."""
    service = PartyContactService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of))
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, party_contact_csv(rows), unit="tenants")
    body = table(
        ["code", "tenant", "leases", "email", "post"],
        [
            [
                row.party_code,
                row.tenant,
                str(row.leases),
                row.email or "-",
                "yes" if row.has_post else "no",
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.without_email} of {total.tenants} tenants have no email; "
        f"{total.unreachable} have no way to receive a letter at all",
    )
    payload = {
        "tenants": [{**asdict(row), "unreachable": row.is_unreachable} for row in rows],
        "total": asdict(total),
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no tenant runs a lease")
