"""Rent per unit of area, against the rest of the property."""

from __future__ import annotations

from dataclasses import asdict

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import rent_per_area_csv
from leasewright.service.rent_per_area import RentPerAreaService


@report_group.command("rent-per-area")
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_rent_per_area(app: AppContext, csv_path: str | None) -> tuple[int, str]:
    """Which rents sit far from the property's rent per square metre."""
    service = RentPerAreaService(app.database, app.audit)
    rows, total = service.rows()
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, rent_per_area_csv(rows), unit="leases")
    body = table(
        ["lease", "property", "unit", "rent", "per sqm", "property per sqm", "ratio"],
        [
            [
                row.lease_code,
                row.property_code,
                row.unit_code,
                money_column(row.rent_cents),
                money_column(row.per_sqm_cents),
                money_column(row.property_per_sqm_cents),
                f"{row.ratio_milli / 1000:.2f}x",
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.outliers} of {total.compared} running leases sit at more than twice or less than "
        "half their property's rent per square metre, the widest at "
        f"{total.widest_milli / 1000:.2f}x",
    )
    payload = {"leases": [asdict(row) for row in rows], "total": asdict(total)}
    return EXIT_ANSWERED, choose(
        app.json_mode, payload, answer or "every rent sits near its property"
    )
