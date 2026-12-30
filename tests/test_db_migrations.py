"""Migrations: contiguity, atomicity, checksum drift and the resulting schema."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from leasewright.db import migrations
from leasewright.db.connection import Database
from leasewright.db.migrations import (
    MIGRATIONS,
    Migration,
    applied_migrations,
    apply_migrations,
    check_contiguity,
    current_version,
)
from leasewright.errors import EnvironmentProblem

EXPECTED_TABLES = {
    "properties",
    "units",
    "parties",
    "charge_codes",
    "leases",
    "lease_escalations",
    "lease_charges",
    "invoices",
    "invoice_lines",
    "payments",
    "payment_applications",
    "cam_pools",
    "cam_allocations",
    "audit_log",
    "schema_migrations",
}


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    handle = Database.open(tmp_path / "roll.db")
    apply_migrations(handle)
    yield handle
    handle.close()


def test_registry_is_contiguous() -> None:
    check_contiguity()
    assert [migration.version for migration in MIGRATIONS] == list(range(1, len(MIGRATIONS) + 1))


@pytest.mark.parametrize(
    "versions",
    [[1, 3], [2, 1], [1, 1], [0, 1]],
)
def test_contiguity_refuses_a_broken_registry(versions: list[int]) -> None:
    broken = tuple(Migration(version, f"m{version}", ("SELECT 1",)) for version in versions)
    with pytest.raises(EnvironmentProblem):
        check_contiguity(broken)


def test_apply_reports_the_version(database: Database) -> None:
    assert current_version(database) == len(MIGRATIONS)


def test_migrating_a_version_22_book_preserves_the_issued_invoice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "old.db"
    old = Database.open(path)
    try:
        with monkeypatch.context() as patch:
            patch.setattr(migrations, "MIGRATIONS", MIGRATIONS[:22])
            assert apply_migrations(old) == 22
        old.execute(
            "INSERT INTO properties (code, name, street, city, country_code, "
            "created_at, updated_at) "
            "VALUES ('P1', 'Depot', 'Main', 'Springfield', 'US', 'now', 'now')"
        )
        old.execute(
            "INSERT INTO units (property_id, code, area_milli_sqm, status, market_rent_cents, "
            "created_at, updated_at) VALUES (1, 'A', 100000, 'vacant', 1000, 'now', 'now')"
        )
        old.execute(
            "INSERT INTO parties (code, legal_name, created_at, updated_at) "
            "VALUES ('T', 'Acme', 'now', 'now')"
        )
        old.execute(
            "INSERT INTO leases (code, unit_id, party_id, status, start_date, proration_basis, "
            "base_rent_cents, created_at, updated_at) "
            "VALUES ('L', 1, 1, 'active', '2026-01-01', 'actual_actual', 100000, 'now', 'now')"
        )
        old.execute(
            "INSERT INTO invoices (number, lease_id, period_start, period_end, "
            "issue_date, due_date, "
            "status, subtotal_cents, tax_cents, total_cents, created_at, updated_at) "
            "VALUES ('OLD', 1, '2026-01-01', '2026-01-31', '2026-01-01', '2026-02-01', "
            "'issued', 110000, 1000, 111000, 'now', 'now')"
        )
        before = dict(old.query("SELECT * FROM invoices")[0])
    finally:
        old.close()
    reopened = Database.open(path)
    try:
        assert apply_migrations(reopened) == len(MIGRATIONS)
        assert reopened.scalar("SELECT tax_rate_bp FROM leases") is None
        assert dict(reopened.query("SELECT * FROM invoices")[0]) == before
        assert apply_migrations(reopened) == len(MIGRATIONS)
    finally:
        reopened.close()


def test_fresh_database_has_version_zero(tmp_path: Path) -> None:
    handle = Database.open(tmp_path / "empty.db")
    try:
        assert current_version(handle) == 0
    finally:
        handle.close()


def test_every_expected_table_exists(database: Database) -> None:
    rows = database.query("SELECT name FROM sqlite_master WHERE type = 'table'")
    names = {row["name"] for row in rows}
    assert names >= EXPECTED_TABLES


def test_apply_is_idempotent(database: Database) -> None:
    before = applied_migrations(database)
    assert apply_migrations(database) == len(MIGRATIONS)
    assert applied_migrations(database) == before


def test_edited_migration_is_refused(database: Database) -> None:
    database.execute("UPDATE schema_migrations SET checksum = 'tampered' WHERE version = 1")
    with pytest.raises(EnvironmentProblem) as caught:
        apply_migrations(database)
    assert caught.value.details["version"] == 1


def test_audit_log_refuses_a_blank_actor(database: Database) -> None:
    with pytest.raises(EnvironmentProblem):
        database.execute(
            "INSERT INTO audit_log (occurred_at, actor, action, entity, entity_id) "
            "VALUES ('2026-01-01T00:00:00', '   ', 'create', 'lease', '1')"
        )


def test_units_refuse_a_non_positive_area(database: Database) -> None:
    database.execute(
        "INSERT INTO properties (code, name, street, city, country_code, created_at, updated_at) "
        "VALUES ('P1', 'Depot', '1 Main', 'Springfield', 'US', 'now', 'now')"
    )
    with pytest.raises(EnvironmentProblem):
        database.execute(
            "INSERT INTO units (property_id, code, area_milli_sqm, status, market_rent_cents, "
            "created_at, updated_at) VALUES (1, 'U1', 0, 'vacant', 1000, 'now', 'now')"
        )


def test_invoices_are_unique_per_lease_and_period(database: Database) -> None:
    database.execute(
        "INSERT INTO properties (code, name, street, city, country_code, created_at, updated_at) "
        "VALUES ('P1', 'Depot', '1 Main', 'Springfield', 'US', 'now', 'now')"
    )
    database.execute(
        "INSERT INTO units (property_id, code, area_milli_sqm, status, market_rent_cents, "
        "created_at, updated_at) VALUES (1, 'U1', 100000, 'vacant', 1000, 'now', 'now')"
    )
    database.execute(
        "INSERT INTO parties (code, legal_name, created_at, updated_at) "
        "VALUES ('T1', 'Acme', 'now', 'now')"
    )
    database.execute(
        "INSERT INTO leases (code, unit_id, party_id, status, start_date, proration_basis, "
        "base_rent_cents, created_at, updated_at) "
        "VALUES ('L1', 1, 1, 'active', '2026-01-01', 'actual_actual', 100000, 'now', 'now')"
    )
    insert = (
        "INSERT INTO invoices (number, lease_id, period_start, period_end, issue_date, due_date, "
        "status, subtotal_cents, tax_cents, total_cents, created_at, updated_at) "
        "VALUES (?, 1, '2026-01-01', '2026-01-31', '2026-01-01', '2026-02-01', 'issued', "
        "100000, 0, 100000, 'now', 'now')"
    )
    database.execute(insert, ("INV-1",))
    with pytest.raises(EnvironmentProblem):
        database.execute(insert, ("INV-2",))


def test_deleting_a_lease_cascades_to_its_escalations(database: Database) -> None:
    database.execute(
        "INSERT INTO properties (code, name, street, city, country_code, created_at, updated_at) "
        "VALUES ('P1', 'Depot', '1 Main', 'Springfield', 'US', 'now', 'now')"
    )
    database.execute(
        "INSERT INTO units (property_id, code, area_milli_sqm, status, market_rent_cents, "
        "created_at, updated_at) VALUES (1, 'U1', 100000, 'vacant', 1000, 'now', 'now')"
    )
    database.execute(
        "INSERT INTO parties (code, legal_name, created_at, updated_at) "
        "VALUES ('T1', 'Acme', 'now', 'now')"
    )
    database.execute(
        "INSERT INTO leases (code, unit_id, party_id, status, start_date, proration_basis, "
        "base_rent_cents, created_at, updated_at) "
        "VALUES ('L1', 1, 1, 'active', '2026-01-01', 'actual_actual', 100000, 'now', 'now')"
    )
    database.execute(
        "INSERT INTO lease_escalations (lease_id, effective_date, kind, percent_bp, created_at) "
        "VALUES (1, '2027-01-01', 'fixed_percent', 300, 'now')"
    )
    database.execute("DELETE FROM leases WHERE id = 1")
    assert database.scalar("SELECT count(*) FROM lease_escalations") == 0
