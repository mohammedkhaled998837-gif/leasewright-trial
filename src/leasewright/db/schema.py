"""The schema of the first release: the tables every install starts with.

Every amount is integer USD cents and every area is integer thousandths of a square metre,
so no table holds a float. Enumerations are stored as text and validated by the domain
layer, which keeps the database readable to anyone with a SQL prompt while the rules stay in
one place in Python.

What came after the first release is not here: each migration's statements live in
:mod:`leasewright.db.migration_sql`, and :mod:`leasewright.db.migrations` puts the two in
version order. Keeping the starting schema apart from the changes made to it is what makes
both readable - one file describes a database, the other describes its history.
"""

from __future__ import annotations

PORTFOLIO_TABLES: tuple[str, ...] = (
    """
    CREATE TABLE properties (
        id INTEGER PRIMARY KEY,
        code TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL,
        street TEXT NOT NULL,
        city TEXT NOT NULL,
        region TEXT,
        postal_code TEXT,
        country_code TEXT NOT NULL,
        currency TEXT NOT NULL DEFAULT 'USD',
        timezone TEXT NOT NULL DEFAULT 'UTC',
        fiscal_year_start_month INTEGER NOT NULL DEFAULT 1
            CHECK (fiscal_year_start_month BETWEEN 1 AND 12),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE units (
        id INTEGER PRIMARY KEY,
        property_id INTEGER NOT NULL REFERENCES properties (id) ON DELETE RESTRICT,
        code TEXT NOT NULL,
        name TEXT,
        floor TEXT,
        area_milli_sqm INTEGER NOT NULL CHECK (area_milli_sqm > 0),
        status TEXT NOT NULL,
        market_rent_cents INTEGER NOT NULL CHECK (market_rent_cents >= 0),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        UNIQUE (property_id, code)
    )
    """,
    """
    CREATE TABLE parties (
        id INTEGER PRIMARY KEY,
        code TEXT NOT NULL UNIQUE,
        legal_name TEXT NOT NULL,
        contact_name TEXT,
        email TEXT,
        phone TEXT,
        tax_id TEXT,
        billing_street TEXT,
        billing_city TEXT,
        billing_region TEXT,
        billing_postal_code TEXT,
        billing_country_code TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE charge_codes (
        id INTEGER PRIMARY KEY,
        code TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL,
        kind TEXT NOT NULL,
        taxable INTEGER NOT NULL DEFAULT 0 CHECK (taxable IN (0, 1)),
        allocation_basis TEXT NOT NULL,
        created_at TEXT NOT NULL
    )
    """,
)


LEASE_TABLES: tuple[str, ...] = (
    """
    CREATE TABLE leases (
        id INTEGER PRIMARY KEY,
        code TEXT NOT NULL UNIQUE,
        unit_id INTEGER NOT NULL REFERENCES units (id) ON DELETE RESTRICT,
        party_id INTEGER NOT NULL REFERENCES parties (id) ON DELETE RESTRICT,
        status TEXT NOT NULL,
        start_date TEXT NOT NULL,
        end_date TEXT,
        billing_day INTEGER NOT NULL DEFAULT 1 CHECK (billing_day BETWEEN 1 AND 31),
        proration_basis TEXT NOT NULL,
        base_rent_cents INTEGER NOT NULL CHECK (base_rent_cents >= 0),
        deposit_cents INTEGER NOT NULL DEFAULT 0 CHECK (deposit_cents >= 0),
        notice_days INTEGER NOT NULL DEFAULT 0 CHECK (notice_days >= 0),
        terminated_on TEXT,
        termination_reason TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE lease_escalations (
        id INTEGER PRIMARY KEY,
        lease_id INTEGER NOT NULL REFERENCES leases (id) ON DELETE CASCADE,
        effective_date TEXT NOT NULL,
        kind TEXT NOT NULL,
        percent_bp INTEGER,
        amount_cents INTEGER,
        floor_bp INTEGER,
        cap_bp INTEGER,
        note TEXT,
        created_at TEXT NOT NULL,
        UNIQUE (lease_id, effective_date)
    )
    """,
    """
    CREATE TABLE lease_charges (
        id INTEGER PRIMARY KEY,
        lease_id INTEGER NOT NULL REFERENCES leases (id) ON DELETE CASCADE,
        charge_code_id INTEGER NOT NULL REFERENCES charge_codes (id) ON DELETE RESTRICT,
        amount_cents INTEGER NOT NULL,
        frequency TEXT NOT NULL,
        start_date TEXT NOT NULL,
        end_date TEXT,
        created_at TEXT NOT NULL
    )
    """,
)


MONEY_TABLES: tuple[str, ...] = (
    """
    CREATE TABLE invoices (
        id INTEGER PRIMARY KEY,
        number TEXT NOT NULL UNIQUE,
        lease_id INTEGER NOT NULL REFERENCES leases (id) ON DELETE RESTRICT,
        period_start TEXT NOT NULL,
        period_end TEXT NOT NULL,
        issue_date TEXT NOT NULL,
        due_date TEXT NOT NULL,
        status TEXT NOT NULL,
        subtotal_cents INTEGER NOT NULL,
        tax_cents INTEGER NOT NULL,
        total_cents INTEGER NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        UNIQUE (lease_id, period_start, period_end)
    )
    """,
    """
    CREATE TABLE invoice_lines (
        id INTEGER PRIMARY KEY,
        invoice_id INTEGER NOT NULL REFERENCES invoices (id) ON DELETE CASCADE,
        charge_code_id INTEGER NOT NULL REFERENCES charge_codes (id) ON DELETE RESTRICT,
        description TEXT NOT NULL,
        period_start TEXT NOT NULL,
        period_end TEXT NOT NULL,
        amount_cents INTEGER NOT NULL,
        taxable INTEGER NOT NULL DEFAULT 0 CHECK (taxable IN (0, 1)),
        source TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE payments (
        id INTEGER PRIMARY KEY,
        lease_id INTEGER NOT NULL REFERENCES leases (id) ON DELETE RESTRICT,
        received_on TEXT NOT NULL,
        amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
        unapplied_cents INTEGER NOT NULL CHECK (unapplied_cents >= 0),
        method TEXT NOT NULL,
        reference TEXT,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE payment_applications (
        id INTEGER PRIMARY KEY,
        payment_id INTEGER NOT NULL REFERENCES payments (id) ON DELETE CASCADE,
        invoice_id INTEGER NOT NULL REFERENCES invoices (id) ON DELETE RESTRICT,
        amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
        applied_on TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE cam_pools (
        id INTEGER PRIMARY KEY,
        property_id INTEGER NOT NULL REFERENCES properties (id) ON DELETE RESTRICT,
        fiscal_year INTEGER NOT NULL,
        name TEXT NOT NULL,
        total_cents INTEGER NOT NULL CHECK (total_cents >= 0),
        status TEXT NOT NULL,
        created_at TEXT NOT NULL,
        UNIQUE (property_id, fiscal_year, name)
    )
    """,
    """
    CREATE TABLE cam_allocations (
        id INTEGER PRIMARY KEY,
        pool_id INTEGER NOT NULL REFERENCES cam_pools (id) ON DELETE CASCADE,
        lease_id INTEGER NOT NULL REFERENCES leases (id) ON DELETE RESTRICT,
        share_bp INTEGER NOT NULL CHECK (share_bp BETWEEN 0 AND 10000),
        amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
        UNIQUE (pool_id, lease_id)
    )
    """,
)


AUDIT_TABLES: tuple[str, ...] = (
    """
    CREATE TABLE audit_log (
        id INTEGER PRIMARY KEY,
        occurred_at TEXT NOT NULL,
        actor TEXT NOT NULL CHECK (length(trim(actor)) > 0),
        action TEXT NOT NULL,
        entity TEXT NOT NULL,
        entity_id TEXT NOT NULL,
        details TEXT NOT NULL DEFAULT '{}'
    )
    """,
)


INDEXES: tuple[str, ...] = (
    "CREATE INDEX idx_units_property ON units (property_id)",
    "CREATE INDEX idx_leases_unit ON leases (unit_id)",
    "CREATE INDEX idx_leases_party ON leases (party_id)",
    "CREATE INDEX idx_leases_status ON leases (status, start_date)",
    "CREATE INDEX idx_lease_escalations_lease ON lease_escalations (lease_id, effective_date)",
    "CREATE INDEX idx_lease_charges_lease ON lease_charges (lease_id)",
    "CREATE INDEX idx_invoices_lease ON invoices (lease_id, status)",
    "CREATE INDEX idx_invoice_lines_invoice ON invoice_lines (invoice_id)",
    "CREATE INDEX idx_payments_lease ON payments (lease_id, received_on)",
    "CREATE INDEX idx_payment_applications_invoice ON payment_applications (invoice_id)",
    "CREATE INDEX idx_payment_applications_payment ON payment_applications (payment_id)",
    "CREATE INDEX idx_cam_pools_property ON cam_pools (property_id, fiscal_year)",
    "CREATE INDEX idx_audit_entity ON audit_log (entity, entity_id)",
)

SCHEMA_V1: tuple[str, ...] = (
    *PORTFOLIO_TABLES,
    *LEASE_TABLES,
    *MONEY_TABLES,
    *AUDIT_TABLES,
    *INDEXES,
)
