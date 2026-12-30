"""The cost a CAM pool states against the cost it put on the tenants."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import cam_allocated_csv
from leasewright.service.cam_allocated import CamAllocatedService


@report_group.command("cam-allocated")
@AS_OF_OPTION
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_cam_allocated(
    app: AppContext, as_of: datetime | None, csv_path: str | None
) -> tuple[int, str]:
    """Which pools were spread over the tenants and which the owner is carrying."""
    service = CamAllocatedService(app.database, app.audit)
    rows, total = service.rows(as_of=app.day_of(as_of))
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, cam_allocated_csv(rows), unit="pools")
    body = table(
        ["pool", "property", "year", "status", "total", "allocated", "owner", "tenants"],
        [
            [
                row.name,
                row.property_code,
                str(row.fiscal_year),
                row.status,
                money_column(row.total_cents),
                money_column(row.allocated_cents),
                money_column(row.owner_cents),
                str(row.tenants),
            ]
            for row in rows
        ],
    )
    answer = section(
        body,
        f"{total.unallocated} of {total.pools} pools were never spread; the owner carries "
        f"{money_column(total.owner_cents)} across the rest",
    )
    payload = {
        "pools": [
            {**asdict(row), "owner_cents": row.owner_cents, "is_unallocated": row.is_unallocated}
            for row in rows
        ],
        "total": asdict(total),
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer or "no CAM pool is on the books")
