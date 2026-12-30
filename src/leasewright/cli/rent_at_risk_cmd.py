"""How much of the roll the tenants the office already has a concern about carry.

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
from leasewright.io.exports import rent_at_risk_csv
from leasewright.service.rent_at_risk import RentAtRiskService


@report_group.command("rent-at-risk")
@AS_OF_OPTION
@PROPERTY_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_rent_at_risk(
    app: AppContext,
    as_of: datetime | None,
    property_code: str | None,
    csv_path: str | None,
) -> tuple[int, str]:
    """The rent carried by the tenants the scorecard already flags."""
    service = RentAtRiskService(app.database, app.audit)
    rows = service.rows(as_of=app.day_of(as_of), property_code=property_code)
    total = service.total(rows)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, rent_at_risk_csv(rows), unit="tenants")
    body = table(
        ["tenant", "concerns", "rent", "flagged"],
        [
            [
                row.tenant,
                str(row.concerns),
                money_column(row.rent_cents),
                "yes" if row.is_flagged else "no",
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.flagged_tenants} of {total.tenants} tenants are flagged and carry "
        f"{total.flagged_bp / 100:.1f}% of the roll",
    )
    payload = {"tenants": [asdict(row) for row in rows], "total": asdict(total)}
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no tenant is on the roll")


GROUPS = ()
