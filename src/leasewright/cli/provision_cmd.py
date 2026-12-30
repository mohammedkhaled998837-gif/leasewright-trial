"""The bad-debt provision an ageing implies.

Its own module rather than another command on `report_money_cmd`, which already carries the arrears
and the ageing.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.options import AS_OF_OPTION, csv_option
from leasewright.cli.render import choose, money_column, section, table
from leasewright.cli.report_cmd import report_group, write_sheet_answer
from leasewright.io.exports import (
    lease_provision_csv,
    provision_band_csv,
    provision_csv,
    provision_rate_csv,
)
from leasewright.service.provision import ProvisionService
from leasewright.service.provision import by_band as provision_by_band
from leasewright.service.provision import by_rate as provision_by_rate


@report_group.command("provision")
@AS_OF_OPTION
@click.option(
    "--by-rate",
    "by_rate_flag",
    is_flag=True,
    help="Add the provision up per rate applied instead of listing every bucket.",
)
@click.option(
    "--by-band",
    "by_band_flag",
    is_flag=True,
    help="Band the buckets by how much is outstanding instead of listing them.",
)
@click.option(
    "--by-bucket",
    "by_bucket",
    is_flag=True,
    help="Group the provision by ageing bucket, which is the view the accounts carry.",
)
@click.option(
    "--by-lease",
    "by_lease",
    is_flag=True,
    help="Group the provision by lease, which is the line a tenant ledger carries.",
)
@click.option(
    "--rate-bp",
    "rate_bp",
    multiple=True,
    help="A rate for one bucket, written BUCKET=BP, so 1-30=750. Repeatable.",
)
@csv_option("Write the same rows to a spreadsheet instead of printing them.")
@pass_app
def report_provision(  # noqa: PLR0911 - one return per output shape
    app: AppContext,
    as_of: datetime | None,
    by_bucket: bool,
    by_band_flag: bool,
    by_rate_flag: bool,
    by_lease: bool,
    rate_bp: tuple[str, ...],
    csv_path: str | None,
) -> tuple[int, str]:
    """What the open money is expected to lose, by ageing bucket or by lease."""
    if by_bucket and by_lease:
        raise click.UsageError("--by-bucket and --by-lease answer different questions; pick one")
    rates = _rates(rate_bp)
    service = ProvisionService(app.database, app.audit)
    if by_rate_flag:
        report = service.provision(as_of=app.day_of(as_of), rates_bp=rates)
        rate_rows = provision_by_rate(list(report.rows))
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, provision_rate_csv(rate_rows), unit="rates")
        body = table(
            ["rate %", "buckets", "owed", "set aside"],
            [
                [
                    f"{item.rate_bp / 100:.1f}",
                    str(item.buckets),
                    money_column(item.outstanding_cents),
                    money_column(item.provision_cents),
                ]
                for item in rate_rows
            ],
        )
        return EXIT_ANSWERED, choose(app.json_mode, rate_rows, body or "nothing is owed")
    if by_band_flag:
        report = service.provision(as_of=app.day_of(as_of), rates_bp=rates)
        bands = provision_by_band(list(report.rows))
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, provision_band_csv(bands), unit="bands")
        body = table(
            ["band", "buckets", "owed", "set aside"],
            [
                [
                    item.band,
                    str(item.buckets),
                    money_column(item.outstanding_cents),
                    money_column(item.provision_cents),
                ]
                for item in bands
            ],
        )
        return EXIT_ANSWERED, choose(app.json_mode, bands, body or "nothing is owed")
    if by_lease:
        leases = service.by_lease(as_of=app.day_of(as_of), rates_bp=rates)
        if csv_path is not None:
            return write_sheet_answer(app, csv_path, lease_provision_csv(leases), unit="leases")
        body = table(
            ["lease", "tenant", "outstanding", "worst bucket", "provision"],
            [
                [
                    row.lease_code,
                    row.tenant,
                    money_column(row.outstanding_cents),
                    row.worst_bucket,
                    money_column(row.provision_cents),
                ]
                for row in leases
            ],
        )
        provision = sum(row.provision_cents for row in leases)
        answer = section(body, f"provision {money_column(provision)}")
        return EXIT_ANSWERED, choose(app.json_mode, [asdict(row) for row in leases], answer)
    report = service.provision(as_of=app.day_of(as_of), rates_bp=rates)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, provision_csv(report), unit="buckets")
    body = table(
        ["bucket", "invoices", "outstanding", "rate %", "provision"],
        [
            [
                row.bucket,
                str(row.invoices),
                money_column(row.outstanding_cents),
                f"{row.rate_bp / 100:.1f}",
                money_column(row.provision_cents),
            ]
            for row in report.rows
        ],
    )
    answer = section(
        body,
        f"outstanding {money_column(report.outstanding_cents)}, "
        f"provision {money_column(report.provision_cents)}",
    )
    payload = {
        "as_of": report.as_of.isoformat(),
        "rows": [asdict(row) for row in report.rows],
        "outstanding_cents": report.outstanding_cents,
        "provision_cents": report.provision_cents,
    }
    return EXIT_ANSWERED, choose(app.json_mode, payload, answer)


def _rates(values: tuple[str, ...]) -> dict[str, int]:
    """The rates a person typed, refusing anything that is not BUCKET=BP."""
    rates: dict[str, int] = {}
    for value in values:
        bucket, _, rate = value.partition("=")
        try:
            rates[bucket.strip()] = int(rate)
        except ValueError as error:
            raise click.BadParameter(f"{value} is not BUCKET=BP") from error
    return rates


GROUPS = ()
