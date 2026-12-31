"""Administrative commands: schema, backups and integrity checks."""

from __future__ import annotations

import click

from leasewright.cli import (
    EXIT_ANSWERED,
    EXIT_NEGATIVE,
    EXIT_UNUSABLE,
    AppContext,
    pass_app,
)
from leasewright.cli.render import choose, key_values, section, table
from leasewright.db.migrations import MIGRATIONS, current_version
from leasewright.errors import EnvironmentProblem
from leasewright.service.backup import backup, restore, verify
from leasewright.service.health import HealthService
from leasewright.store.periods import PeriodStore
from leasewright.version import __version__


@click.group()
def admin_group() -> None:
    """Schema, backups and checks."""


@admin_group.command("migrate")
@pass_app
def admin_migrate(app: AppContext) -> tuple[int, str]:
    """Apply pending migrations to the database."""
    version = current_version(app.database)
    text = key_values(
        [("schema version", str(version)), ("known migrations", str(len(MIGRATIONS)))]
    )
    return EXIT_ANSWERED, choose(
        app.json_mode, {"schema_version": version, "migrations": len(MIGRATIONS)}, text
    )


@admin_group.command("backup")
@click.argument("target")
@pass_app
def admin_backup(app: AppContext, target: str) -> tuple[int, str]:
    """Copy the database to a new file, refusing to overwrite one."""
    written = backup(app.database, target)
    text = key_values(
        [("backup", str(written)), ("schema version", str(current_version(app.database)))]
    )
    return EXIT_ANSWERED, choose(app.json_mode, {"path": str(written)}, text)


@admin_group.command("verify-backup")
@click.argument("source")
@pass_app
def admin_verify_backup(app: AppContext, source: str) -> tuple[int, str]:
    """Check that a backup is a healthy leasewright database."""
    version = verify(source)
    text = key_values([("backup", source), ("schema version", str(version)), ("integrity", "ok")])
    return EXIT_ANSWERED, choose(app.json_mode, {"path": source, "schema_version": version}, text)


@admin_group.command("restore")
@click.argument("source")
@pass_app
def admin_restore(app: AppContext, source: str) -> tuple[int, str]:
    """Replace the live database with a verified backup."""
    app.database.close()
    try:
        written, version = restore(source, app.config.database_path)
    except OSError as exc:
        raise EnvironmentProblem(f"restore failed: {exc}", path=app.config.database_path) from exc
    text = key_values(
        [
            ("restored", str(written)),
            ("schema version", str(version)),
            ("previous file", str(written) + ".pre-restore"),
        ]
    )
    return EXIT_ANSWERED, choose(
        app.json_mode, {"path": str(written), "schema_version": version}, text
    )


@admin_group.command("doctor")
@pass_app
def admin_doctor(app: AppContext) -> tuple[int, str]:
    """Check the database, the schema version and the build."""
    integrity = app.database.scalar("PRAGMA integrity_check")
    version = current_version(app.database)
    healthy = integrity == "ok" and version == len(MIGRATIONS)
    # The same invariants the healthcheck runs, so the self-check a person reads
    # and the check a nightly job reads cannot disagree.
    report = HealthService(app.database, app.audit).check(today=app.today)
    closed = PeriodStore(app.database, app.audit).closed_months()
    rows: list[tuple[str, str]] = [
        ("leasewright", __version__),
        ("database", app.config.database_path),
        ("integrity", str(integrity)),
        ("schema version", f"{version} of {len(MIGRATIONS)}"),
        ("closed periods", ", ".join(closed) or "none"),
    ]
    if report.failures:
        rows.append(
            (
                "failed checks",
                "; ".join(f"{check.name}: {check.detail}" for check in report.failures),
            )
        )
    healthy = healthy and report.healthy
    text = key_values(rows)
    status = EXIT_ANSWERED if healthy else EXIT_UNUSABLE
    return status, choose(
        app.json_mode,
        {
            "version": __version__,
            "integrity": integrity,
            "schema_version": version,
            "closed_periods": closed,
            "failed_checks": [check.name for check in report.failures],
            "failure_details": [check.detail for check in report.failures],
            "healthy": healthy,
        },
        text,
    )


GROUPS = (admin_group,)


@admin_group.command("healthcheck")
@click.option("--quiet", is_flag=True, help="Print nothing; report through the exit status.")
@pass_app
def admin_healthcheck(app: AppContext, quiet: bool) -> tuple[int, str]:
    """Answer whether this install is fit to run. Exit 1 when it is not.

    A container's HEALTHCHECK and a nightly wrapper both call this, so the
    answer has to fit in an exit status as well as in a sentence.
    """
    report = HealthService(app.database, app.audit).check(today=app.today)
    status = EXIT_ANSWERED if report.healthy else EXIT_NEGATIVE
    if quiet:
        return status, ""
    text = table(
        ["check", "status", "detail"],
        [[check.name, check.status, check.detail] for check in report.checks],
    )
    summary = "healthy" if report.healthy else f"unhealthy: {len(report.failures)} failed"
    return status, choose(
        app.json_mode,
        {"healthy": report.healthy, "checks": report.checks},
        section(text, summary),
    )
