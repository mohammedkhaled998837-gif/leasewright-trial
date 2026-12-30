"""What each lease earns a square metre, which is how two units of different size compare.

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
from leasewright.io.exports import rent_yield_csv
from leasewright.service.rent_yield import RentYieldService


@report_group.command("rent-yield")
@AS_OF_OPTION
@PROPERTY_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_rent_yield(
    app: AppContext,
    as_of: datetime | None,
    property_code: str | None,
    csv_path: str | None,
) -> tuple[int, str]:
    """What each running lease earns a square metre a year, beside what its unit asks."""
    service = RentYieldService(app.database, app.audit)
    rows = service.rows(as_of=app.day_of(as_of), property_code=property_code)
    totals = service.totals(rows)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, rent_yield_csv(rows), unit="leases")
    body = table(
        ["lease", "unit", "sqm", "rent / sqm", "market / sqm", "gap"],
        [
            [
                row.lease_code,
                row.unit_code,
                f"{row.area_sqm:.1f}",
                money_column(row.rent_per_sqm_cents),
                money_column(row.market_per_sqm_cents),
                f"{row.gap_bp / 100:+.1f}%",
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"the roll earns {money_column(totals.rent_per_sqm_cents)} a sqm against "
        f"{money_column(totals.market_per_sqm_cents)} asked",
    )
    payload = {"leases": [asdict(row) for row in rows], "totals": asdict(totals)}
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer)


GROUPS = ()
