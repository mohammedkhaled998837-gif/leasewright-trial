"""How much of the roll one tenant carries, which is what losing that tenant would cost.

Its own module rather than another command on `report_cmd`, which is already past the size where the
next report belongs somewhere else.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import PROPERTY_OPTION, report_group, write_sheet_answer
from leasewright.io.exports import tenant_share_csv
from leasewright.service.tenant_concentration import TenantConcentrationService


@report_group.command("tenant-concentration")
@AS_OF_OPTION
@PROPERTY_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_tenant_concentration(
    app: AppContext,
    as_of: datetime | None,
    property_code: str | None,
    csv_path: str | None,
) -> tuple[int, str]:
    """The running rent per tenant and how much of the roll the largest carry."""
    service = TenantConcentrationService(app.database, app.audit)
    found, total = service.build(as_of=app.day_of(as_of), property_code=property_code)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, tenant_share_csv(found), unit="tenants")
    body = table(
        ["tenant", "leases", "rent", "share of the roll"],
        [
            [
                item.tenant,
                str(item.leases),
                money_column(item.rent_cents),
                f"{item.share_bp / 100:.1f}%",
            ]
            for item in found
        ],
    )
    answer = section(
        body,
        f"{total.tenants} tenants carry the roll: the largest {total.top1_bp / 100:.1f}%, "
        f"the top three {total.top3_bp / 100:.1f}%, the top five {total.top5_bp / 100:.1f}%",
    )
    payload = {"tenants": [asdict(item) for item in found], "total": asdict(total)}
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no lease is running")


GROUPS = ()
