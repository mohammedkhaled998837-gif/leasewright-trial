"""Commands for concessions and guarantees: free rent and who stands behind a lease."""

from __future__ import annotations

from datetime import datetime

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.answer import answer_table
from leasewright.cli.billing_cmd import DAY_OPTION
from leasewright.cli.lease_cmd import lease_group
from leasewright.cli.options import csv_option
from leasewright.cli.render import choose, key_values, money_column
from leasewright.cli.report_cmd import write_sheet_answer
from leasewright.io.exports import guarantors_csv
from leasewright.store.guarantees import GuarantorStore
from leasewright.store.lease_terms import AbatementStore
from leasewright.store.portfolio import PartyStore

# These groups attach themselves to the lease group when this module is
# imported, so registration is the import itself.
GROUPS: tuple[click.Group, ...] = ()


@lease_group.group("abatement")
def abatement_group() -> None:
    """Free rent and concessions: windows where part of the rent is given up."""


@abatement_group.command("add")
@click.argument("lease_code")
@click.option("--from", "start", required=True, type=DAY_OPTION, help="First abated day.")
@click.option("--to", "end", required=True, type=DAY_OPTION, help="Last abated day.")
@click.option("--percent", default=100.0, show_default=True, type=click.FloatRange(0.01, 100.0))
@click.option("--reason", required=True, help="Why the rent is given up.")
@pass_app
def abatement_add(
    app: AppContext,
    lease_code: str,
    start: datetime,
    end: datetime,
    percent: float,
    reason: str,
) -> tuple[int, str]:
    """Record an abatement window on a lease."""

    lease = app.lease(lease_code)
    percent_bp = round(percent * 100)
    abatement = AbatementStore(app.database, app.audit).create(
        **app.stamp_kwargs(),
        lease_id=lease.id,
        start_date=start.date(),
        end_date=end.date(),
        percent_bp=percent_bp,
        reason=reason,
    )
    text = key_values(
        [
            ("abatement", str(abatement.id)),
            ("lease", lease.code),
            ("from", abatement.start_date.isoformat()),
            ("to", abatement.end_date.isoformat()),
            ("percent", f"{abatement.percent_bp / 100:.2f}"),
            ("reason", abatement.reason),
        ]
    )
    return EXIT_ANSWERED, choose(app.json_mode, abatement, text)


@abatement_group.command("list")
@click.argument("lease_code")
@pass_app
def abatement_list(app: AppContext, lease_code: str) -> tuple[int, str]:
    """Every abatement on a lease, oldest first."""

    lease = app.lease(lease_code)
    rows = AbatementStore(app.database, app.audit).all(lease.id)
    return answer_table(
        app,
        ["id", "from", "to", "percent", "reason"],
        [
            [
                str(row.id),
                row.start_date.isoformat(),
                row.end_date.isoformat(),
                f"{row.percent_bp / 100:.2f}",
                row.reason,
            ]
            for row in rows
        ],
        payload=rows,
        empty="no abatements",
    )


@abatement_group.command("remove")
@click.argument("abatement_id", type=int)
@pass_app
def abatement_remove(app: AppContext, abatement_id: int) -> tuple[int, str]:
    """Delete an abatement that was recorded in error."""

    AbatementStore(app.database, app.audit).remove(
        abatement_id, actor=app.require_actor(), occurred_at=app.stamp()
    )
    return EXIT_ANSWERED, choose(
        app.json_mode, {"removed": abatement_id}, f"removed {abatement_id}"
    )


@lease_group.group("guarantor")
def guarantor_group() -> None:
    """Parties standing behind a lease, with an optional cap and expiry."""


@guarantor_group.command("add")
@click.argument("lease_code")
@click.option("--party", "party_code", required=True, help="Party code of the guarantor.")
@click.option("--cap-cents", default=None, type=int, help="Guarantee cap in cents.")
@click.option("--expires", default=None, type=DAY_OPTION, help="Last day the guarantee runs.")
@pass_app
def guarantor_add(
    app: AppContext,
    lease_code: str,
    party_code: str,
    cap_cents: int | None,
    expires: datetime | None,
) -> tuple[int, str]:
    """Add a guarantor to a lease."""

    lease = app.lease(lease_code)
    party = PartyStore(app.database, app.audit).by_code(party_code)
    guarantor = GuarantorStore(app.database, app.audit).create(
        **app.stamp_kwargs(),
        lease_id=lease.id,
        party_id=party.id,
        cap_cents=cap_cents,
        expires_on=None if expires is None else expires.date(),
    )
    text = key_values(
        [
            ("guarantor", str(guarantor.id)),
            ("lease", lease.code),
            ("party", party.legal_name),
            ("cap", "-" if guarantor.cap_cents is None else money_column(guarantor.cap_cents)),
            (
                "expires",
                "-" if guarantor.expires_on is None else guarantor.expires_on.isoformat(),
            ),
        ]
    )
    return EXIT_ANSWERED, choose(app.json_mode, guarantor, text)


@guarantor_group.command("list")
@click.argument("lease_code")
@csv_option("Write the same guarantors to a spreadsheet instead of printing them.")
@pass_app
def guarantor_list(app: AppContext, lease_code: str, csv_path: str | None) -> tuple[int, str]:
    """Every guarantor on a lease."""

    lease = app.lease(lease_code)
    store = GuarantorStore(app.database, app.audit)
    names = store.names(lease.id)
    rows = store.all(lease.id)
    if csv_path is not None:
        return write_sheet_answer(app, csv_path, guarantors_csv(rows, names), unit="guarantors")
    return answer_table(
        app,
        ["id", "guarantor", "cap", "expires"],
        [
            [
                str(row.id),
                names.get(row.party_id, ""),
                "-" if row.cap_cents is None else money_column(row.cap_cents),
                "-" if row.expires_on is None else row.expires_on.isoformat(),
            ]
            for row in rows
        ],
        payload=rows,
        empty="no guarantors",
    )


@guarantor_group.command("remove")
@click.argument("guarantor_id", type=int)
@pass_app
def guarantor_remove(app: AppContext, guarantor_id: int) -> tuple[int, str]:
    """Remove a guarantor from a lease."""

    GuarantorStore(app.database, app.audit).remove(
        guarantor_id, actor=app.require_actor(), occurred_at=app.stamp()
    )
    return EXIT_ANSWERED, choose(
        app.json_mode, {"removed": guarantor_id}, f"removed {guarantor_id}"
    )
