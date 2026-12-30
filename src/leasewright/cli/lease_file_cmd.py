"""Moving leases in and out of the system as spreadsheets.

Creating, showing, updating and ending a lease stay in :mod:`lease_cmd`; the two file commands
are their own module because the lease module had reached 304 lines.
"""

from __future__ import annotations

import click

from leasewright.cli import EXIT_ANSWERED, AppContext, pass_app
from leasewright.cli.import_view import run_import
from leasewright.cli.lease_cmd import lease_group
from leasewright.cli.render import choose, key_values
from leasewright.io.csv_leases import export_leases, import_leases


@lease_group.command("export")
@click.argument("target", type=click.Path(dir_okay=False, writable=True))
@pass_app
def lease_export(app: AppContext, target: str) -> tuple[int, str]:
    """Write every lease to a CSV file."""

    from pathlib import Path

    text = export_leases(app.database)
    Path(target).write_text(text, encoding="utf-8")
    rows = text.count("\n") - 1
    body = key_values([("file", target), ("leases", str(rows))])
    return EXIT_ANSWERED, choose(app.json_mode, {"path": target, "rows": rows}, body)


@lease_group.command("import")
@click.argument("source", type=click.Path(exists=True, dir_okay=False, readable=True))
@pass_app
def lease_import(app: AppContext, source: str) -> tuple[int, str]:
    """Create leases from a CSV file, reporting any rows refused."""

    return run_import(app, source, import_leases, noun="lease")
