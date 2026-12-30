"""Which running leases carry no insurance charge, which is cover nobody bought.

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
from leasewright.io.exports import insurance_gap_csv
from leasewright.service.insurance_gap import InsuranceGapService


@report_group.command("insurance-gap")
@AS_OF_OPTION
@PROPERTY_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_insurance_gap(
    app: AppContext,
    as_of: datetime | None,
    property_code: str | None,
    csv_path: str | None,
) -> tuple[int, str]:
    """The running leases with nothing insuring the unit behind them."""
    service = InsuranceGapService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of), property_code=property_code)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, insurance_gap_csv(rows), unit="leases")
    body = table(
        ["lease", "tenant", "property", "unit", "rent"],
        [
            [
                row.lease_code,
                row.tenant,
                row.property_code,
                row.unit_code,
                money_column(row.rent_cents),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.uncovered_leases} of {total.leases} leases run without insurance, "
        f"{total.uncovered_bp / 100:.1f}% of the rent",
    )
    payload = {"leases": [asdict(row) for row in rows], "total": asdict(total)}
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "every lease carries insurance")


GROUPS = ()
