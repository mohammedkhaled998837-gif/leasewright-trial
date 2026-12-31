"""Append-only migrations, checked for contiguity and applied atomically.

The list below is history: an entry is never edited once shipped, because a
database in the field already ran it. A new entry goes on the end, the numbers
stay contiguous from 1, and a checksum catches an edited entry before it can
produce two different schemas under one version number.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone

from leasewright.db.connection import Database
from leasewright.db.migration_sql import (
    ABATEMENT_TABLES,
    ADJUSTMENT_SOURCE_COLUMN,
    ADJUSTMENT_TABLES,
    ADJUSTMENT_TAX_COLUMN,
    BALANCE_VIEW,
    BALANCE_VIEW_AS_ISSUED,
    CAM_BUDGET,
    CAM_TRUE_UP_TABLES,
    CPI_READINGS,
    DEPOSIT_TABLES,
    DUNNING_TABLES,
    GUARANTOR_TABLES,
    LEASE_TAX_RATE,
    OPERATIONS_TABLES,
    OPTION_TABLES,
    OWNER_DISTRIBUTIONS,
    PAYMENT_REFUNDS,
    PAYMENT_REVERSAL_COLUMNS,
    PERCENTAGE_RENT_TABLES,
    PERIOD_TABLES,
    WRITE_OFF_REVERSAL,
    WRITE_OFF_REVERSAL_VIEW,
    WRITE_OFFS,
    WRITE_OFFS_VIEW,
)
from leasewright.db.percentage_dates import PERCENTAGE_DATES
from leasewright.db.posting_dates import POSTING_DATES
from leasewright.db.schema import SCHEMA_V1
from leasewright.db.tenancies import DATED_TENANCIES
from leasewright.errors import EnvironmentProblem

MIGRATIONS_TABLE = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    checksum TEXT NOT NULL,
    applied_at TEXT NOT NULL
)
"""


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    statements: tuple[str, ...]

    @property
    def checksum(self) -> str:
        digest = hashlib.sha256()
        digest.update(self.name.encode("utf-8"))
        for statement in self.statements:
            digest.update(statement.encode("utf-8"))
        return digest.hexdigest()


MIGRATIONS: tuple[Migration, ...] = (
    Migration(version=1, name="initial portfolio, lease and money schema", statements=SCHEMA_V1),
    Migration(
        version=2,
        name="percentage rent terms and reported sales",
        statements=PERCENTAGE_RENT_TABLES,
    ),
    Migration(
        version=3,
        name="lease options with notice windows",
        statements=OPTION_TABLES,
    ),
    Migration(
        version=4,
        name="dunning events per invoice level",
        statements=DUNNING_TABLES,
    ),
    Migration(
        version=5,
        name="security deposit movements",
        statements=DEPOSIT_TABLES,
    ),
    Migration(
        version=6,
        name="invoice adjustments with a reason",
        statements=ADJUSTMENT_TABLES,
    ),
    Migration(
        version=7,
        name="rent abatement windows",
        statements=ABATEMENT_TABLES,
    ),
    Migration(
        version=8,
        name="lease guarantors with a cap and an expiry",
        statements=GUARANTOR_TABLES,
    ),
    Migration(
        version=9,
        name="closed accounting periods",
        statements=PERIOD_TABLES,
    ),
    Migration(
        version=10,
        name="payment reversals with a reason",
        statements=PAYMENT_REVERSAL_COLUMNS,
    ),
    Migration(
        version=11,
        name="CAM true-ups applied to invoices",
        statements=CAM_TRUE_UP_TABLES,
    ),
    Migration(
        version=12,
        name="counters and the error journal",
        statements=OPERATIONS_TABLES,
    ),
    Migration(
        version=13,
        name="one view for what an invoice still owes",
        statements=BALANCE_VIEW,
    ),
    Migration(
        version=14,
        name="what an invoice adjustment was for",
        statements=ADJUSTMENT_SOURCE_COLUMN,
    ),
    Migration(
        version=15,
        name="the tax a credit note gives back",
        statements=ADJUSTMENT_TAX_COLUMN,
    ),
    Migration(
        version=16,
        name="what an invoice said when it was issued",
        statements=BALANCE_VIEW_AS_ISSUED,
    ),
    Migration(
        version=17,
        name="published CPI changes, one per effective date",
        statements=CPI_READINGS,
    ),
    Migration(
        version=18,
        name="what the owner was paid for a period",
        statements=OWNER_DISTRIBUTIONS,
    ),
    Migration(
        version=19,
        name="debt written off, without rewriting what was billed",
        statements=WRITE_OFFS + WRITE_OFFS_VIEW,
    ),
    Migration(
        version=20,
        name="a write-off reversed when the money turns up",
        statements=WRITE_OFF_REVERSAL + WRITE_OFF_REVERSAL_VIEW,
    ),
    Migration(
        version=21,
        name="what a CAM pool was budgeted to cost",
        statements=CAM_BUDGET,
    ),
    Migration(
        version=22,
        name="money returned to a tenant",
        statements=PAYMENT_REFUNDS,
    ),
    Migration(
        version=23,
        name="tax rate on a lease",
        statements=LEASE_TAX_RATE,
    ),
    Migration(version=24, name="dated corrections and replacement bills", statements=POSTING_DATES),
    Migration(
        version=25,
        name="percentage rent on the day it is billed, and corrected sales",
        statements=PERCENTAGE_DATES,
    ),
    Migration(version=26, name="dated tenancies and CAM bills", statements=DATED_TENANCIES),
)


def check_contiguity(migrations: tuple[Migration, ...] = MIGRATIONS) -> None:
    """Refuse a registry that skips, repeats or reorders a version."""
    expected = list(range(1, len(migrations) + 1))
    actual = [migration.version for migration in migrations]
    if actual != expected:
        raise EnvironmentProblem(
            f"migration versions are not contiguous from 1: {actual}", versions=actual
        )


def applied_migrations(database: Database) -> list[str]:
    """Return the recorded version/name pairs, oldest first."""
    rows = database.query("SELECT version, name, checksum FROM schema_migrations ORDER BY version")
    return [f"{row['version']}:{row['name']}:{row['checksum']}" for row in rows]


def current_version(database: Database) -> int:
    """The highest applied version, or 0 for a database with no schema."""
    value = database.scalar(
        "SELECT max(version) FROM schema_migrations"
        if _has_migrations_table(database)
        else "SELECT 0"
    )
    return int(value or 0)


def _has_migrations_table(database: Database) -> bool:
    row = database.query_one(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'schema_migrations'"
    )
    return row is not None


def apply_migrations(database: Database) -> int:
    """Apply every pending migration in order, each in its own transaction.

    Returns the version the database is on afterwards. A checksum mismatch on
    an already-applied migration is an environment problem, not something to
    patch around: it means this binary and that file disagree about history.
    """
    check_contiguity()
    database.execute(MIGRATIONS_TABLE)
    applied = {
        int(row["version"]): str(row["checksum"])
        for row in database.query("SELECT version, checksum FROM schema_migrations")
    }
    for migration in MIGRATIONS:
        recorded = applied.get(migration.version)
        if recorded is not None:
            if recorded != migration.checksum:
                raise EnvironmentProblem(
                    f"migration {migration.version} was edited after it was applied",
                    version=migration.version,
                    recorded=recorded,
                    current=migration.checksum,
                )
            continue
        rebuild = migration.statements is POSTING_DATES
        # SQLite requires foreign keys off outside the transaction when replacing
        # a referenced table. Validate every child before the replacement commits.
        if rebuild:
            if database.in_transaction:
                raise EnvironmentProblem("the invoice migration needs its own transaction")
            database.execute("PRAGMA foreign_keys = OFF")
        try:
            with database.transaction():
                for statement in migration.statements:
                    database.execute(statement)
                database.insert(
                    "INSERT INTO schema_migrations (version, name, checksum, applied_at) "
                    "VALUES (?, ?, ?, ?)",
                    (
                        migration.version,
                        migration.name,
                        migration.checksum,
                        datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    ),
                )
                if rebuild and database.query("PRAGMA foreign_key_check"):
                    raise EnvironmentProblem("invoice migration would orphan records")
        finally:
            if rebuild:
                database.execute("PRAGMA foreign_keys = ON")
    return current_version(database)
