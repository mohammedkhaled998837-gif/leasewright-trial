"""The statements every migration after the first release applies.

One tuple per migration, in the order the versions run: a table group for a new feature, a
column group for a change to an existing one, and the views the reports read. Nothing here
executes; :mod:`leasewright.db.migrations` owns the registry and the runner, and checks that
the versions stay contiguous.

These statements are history. An entry is never edited once a database in the field has run
it - the checksum recorded with the version catches an edit - so a change goes into a new
tuple on the end, never into an old one.
"""

from __future__ import annotations

PERCENTAGE_RENT_TABLES: tuple[str, ...] = (
    """
    CREATE TABLE percentage_rent_terms (
        id INTEGER PRIMARY KEY,
        lease_id INTEGER NOT NULL UNIQUE REFERENCES leases (id) ON DELETE CASCADE,
        breakpoint_cents INTEGER NOT NULL CHECK (breakpoint_cents >= 0),
        rate_bp INTEGER NOT NULL CHECK (rate_bp BETWEEN 0 AND 10000),
        lease_year_start_month INTEGER NOT NULL CHECK (lease_year_start_month BETWEEN 1 AND 12),
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE sales_reports (
        id INTEGER PRIMARY KEY,
        lease_id INTEGER NOT NULL REFERENCES leases (id) ON DELETE CASCADE,
        period_start TEXT NOT NULL,
        period_end TEXT NOT NULL,
        gross_sales_cents INTEGER NOT NULL CHECK (gross_sales_cents >= 0),
        created_at TEXT NOT NULL,
        UNIQUE (lease_id, period_start, period_end)
    )
    """,
    "CREATE INDEX idx_sales_reports_lease ON sales_reports (lease_id, period_start)",
)


OPTION_TABLES: tuple[str, ...] = (
    """
    CREATE TABLE lease_options (
        id INTEGER PRIMARY KEY,
        lease_id INTEGER NOT NULL REFERENCES leases (id) ON DELETE CASCADE,
        kind TEXT NOT NULL,
        window_start TEXT NOT NULL,
        window_end TEXT NOT NULL,
        notice_days INTEGER NOT NULL DEFAULT 0 CHECK (notice_days >= 0),
        status TEXT NOT NULL,
        exercised_on TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        CHECK (window_end >= window_start)
    )
    """,
    "CREATE INDEX idx_lease_options_lease ON lease_options (lease_id, window_end)",
)


DUNNING_TABLES: tuple[str, ...] = (
    """
    CREATE TABLE dunning_events (
        id INTEGER PRIMARY KEY,
        lease_id INTEGER NOT NULL REFERENCES leases (id) ON DELETE RESTRICT,
        invoice_id INTEGER NOT NULL REFERENCES invoices (id) ON DELETE RESTRICT,
        level INTEGER NOT NULL CHECK (level >= 1),
        label TEXT NOT NULL,
        sent_on TEXT NOT NULL,
        note TEXT,
        created_at TEXT NOT NULL,
        UNIQUE (invoice_id, level)
    )
    """,
    "CREATE INDEX idx_dunning_events_invoice ON dunning_events (invoice_id, level)",
)


DEPOSIT_TABLES: tuple[str, ...] = (
    """
    CREATE TABLE deposit_movements (
        id INTEGER PRIMARY KEY,
        lease_id INTEGER NOT NULL REFERENCES leases (id) ON DELETE RESTRICT,
        kind TEXT NOT NULL,
        amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
        occurred_on TEXT NOT NULL,
        reason TEXT,
        created_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX idx_deposit_movements_lease ON deposit_movements (lease_id, occurred_on)",
)


ADJUSTMENT_TABLES: tuple[str, ...] = (
    """
    CREATE TABLE invoice_adjustments (
        id INTEGER PRIMARY KEY,
        invoice_id INTEGER NOT NULL REFERENCES invoices (id) ON DELETE CASCADE,
        amount_cents INTEGER NOT NULL CHECK (amount_cents != 0),
        reason TEXT NOT NULL CHECK (length(trim(reason)) > 0),
        created_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX idx_invoice_adjustments_invoice ON invoice_adjustments (invoice_id)",
)


ABATEMENT_TABLES: tuple[str, ...] = (
    """
    CREATE TABLE rent_abatements (
        id INTEGER PRIMARY KEY,
        lease_id INTEGER NOT NULL REFERENCES leases (id) ON DELETE CASCADE,
        start_date TEXT NOT NULL,
        end_date TEXT NOT NULL,
        percent_bp INTEGER NOT NULL CHECK (percent_bp > 0 AND percent_bp <= 10000),
        reason TEXT NOT NULL CHECK (length(trim(reason)) > 0),
        created_at TEXT NOT NULL,
        CHECK (end_date >= start_date)
    )
    """,
    "CREATE INDEX idx_rent_abatements_lease ON rent_abatements (lease_id, start_date)",
)


GUARANTOR_TABLES: tuple[str, ...] = (
    """
    CREATE TABLE lease_guarantors (
        id INTEGER PRIMARY KEY,
        lease_id INTEGER NOT NULL REFERENCES leases (id) ON DELETE CASCADE,
        party_id INTEGER NOT NULL REFERENCES parties (id) ON DELETE RESTRICT,
        cap_cents INTEGER CHECK (cap_cents IS NULL OR cap_cents >= 0),
        expires_on TEXT,
        created_at TEXT NOT NULL,
        UNIQUE (lease_id, party_id)
    )
    """,
    "CREATE INDEX idx_lease_guarantors_lease ON lease_guarantors (lease_id)",
)


PERIOD_TABLES: tuple[str, ...] = (
    """
    CREATE TABLE period_events (
        id INTEGER PRIMARY KEY,
        month TEXT NOT NULL CHECK (length(month) = 7),
        action TEXT NOT NULL CHECK (action IN ('close', 'reopen')),
        actor TEXT NOT NULL CHECK (length(trim(actor)) > 0),
        occurred_at TEXT NOT NULL,
        reason TEXT
    )
    """,
    "CREATE INDEX idx_period_events_month ON period_events (month, id)",
)


PAYMENT_REVERSAL_COLUMNS: tuple[str, ...] = (
    "ALTER TABLE payments ADD COLUMN reversed_on TEXT",
    "ALTER TABLE payments ADD COLUMN reversal_reason TEXT",
)

# What an adjustment was for, so the assessment that raised it can find it again. A
# percentage-rent reassessment lands as an adjustment on the year's invoice, and the
# assessment nets it against what the sales imply; without the source it cannot tell its
# own adjustment from a credit note someone typed in by hand.


ADJUSTMENT_SOURCE_COLUMN: tuple[str, ...] = (
    "ALTER TABLE invoice_adjustments ADD COLUMN source TEXT",
)

# What a credit note takes back: the taxable supply it reverses and the tax that goes with
# it, both negative, both fixed when the credit is raised at the rate its invoice charged.
# Credits already on the books carry no split of their own, so the backfill gives each one
# the invoice's taxable share of the supply it reversed, and the tax that share carried; the
# last statement caps the credits on one invoice at the tax that invoice actually charged,
# so no month can report negative tax.


ADJUSTMENT_TAX_COLUMN: tuple[str, ...] = (
    "ALTER TABLE invoice_adjustments ADD COLUMN taxable_cents INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE invoice_adjustments ADD COLUMN tax_cents INTEGER NOT NULL DEFAULT 0",
    """
    UPDATE invoice_adjustments
    SET taxable_cents = -min(
        CAST(round(
            -amount_cents * 1.0
            * (SELECT COALESCE(sum(il.amount_cents), 0) FROM invoice_lines il
               WHERE il.invoice_id = invoice_adjustments.invoice_id AND il.taxable = 1)
            / NULLIF((SELECT sum(il.amount_cents) FROM invoice_lines il
                      WHERE il.invoice_id = invoice_adjustments.invoice_id), 0)
        ) AS INTEGER),
        (SELECT COALESCE(sum(il.amount_cents), 0) FROM invoice_lines il
         WHERE il.invoice_id = invoice_adjustments.invoice_id AND il.taxable = 1)
    )
    WHERE amount_cents < 0
    """,
    """
    UPDATE invoice_adjustments
    SET tax_cents = -min(
        CAST(round(
            -taxable_cents * 1.0
            * (SELECT i.tax_cents FROM invoices i WHERE i.id = invoice_id)
            / NULLIF((SELECT COALESCE(sum(il.amount_cents), 0) FROM invoice_lines il
                      WHERE il.invoice_id = invoice_adjustments.invoice_id
                      AND il.taxable = 1), 0)
        ) AS INTEGER),
        (SELECT i.tax_cents FROM invoices i WHERE i.id = invoice_id)
    )
    WHERE amount_cents < 0
    """,
    """
    UPDATE invoice_adjustments
    SET tax_cents = -CAST(round(
        (SELECT i.tax_cents FROM invoices i WHERE i.id = invoice_id) * 1.0
        * -amount_cents
        / (SELECT -sum(a.amount_cents) FROM invoice_adjustments a
           WHERE a.invoice_id = invoice_adjustments.invoice_id AND a.amount_cents < 0)
    ) AS INTEGER)
    WHERE invoice_id IN (
        SELECT a.invoice_id FROM invoice_adjustments a WHERE a.amount_cents < 0
        GROUP BY a.invoice_id
        HAVING -sum(a.tax_cents) > (SELECT i.tax_cents FROM invoices i WHERE i.id = a.invoice_id)
    )
    """,
)


CAM_TRUE_UP_TABLES: tuple[str, ...] = (
    """
    CREATE TABLE cam_true_ups (
        id INTEGER PRIMARY KEY,
        pool_id INTEGER NOT NULL REFERENCES cam_pools (id) ON DELETE CASCADE,
        lease_id INTEGER NOT NULL REFERENCES leases (id) ON DELETE CASCADE,
        invoice_id INTEGER NOT NULL REFERENCES invoices (id) ON DELETE RESTRICT,
        amount_cents INTEGER NOT NULL,
        applied_on TEXT NOT NULL,
        created_at TEXT NOT NULL,
        UNIQUE (pool_id, lease_id)
    )
    """,
    "CREATE INDEX idx_cam_true_ups_pool ON cam_true_ups (pool_id, lease_id)",
)


OPERATIONS_TABLES: tuple[str, ...] = (
    """
    CREATE TABLE counters (
        name TEXT PRIMARY KEY,
        value INTEGER NOT NULL CHECK (value >= 0),
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE error_journal (
        id INTEGER PRIMARY KEY,
        occurred_at TEXT NOT NULL,
        command TEXT NOT NULL,
        error_code TEXT NOT NULL,
        message TEXT NOT NULL,
        detail TEXT
    )
    """,
    "CREATE INDEX idx_error_journal_occurred ON error_journal (occurred_at, id)",
)

# The one place the money rule lives: what an invoice billed, what has been applied to
# it, and what is still owed. Every report reads this view instead of writing the
# subtraction again, so a change to the rule cannot reach one report and miss another.


BALANCE_VIEW: tuple[str, ...] = (
    """
    CREATE VIEW invoice_balances AS
    SELECT i.id AS invoice_id,
           i.lease_id AS lease_id,
           i.number AS number,
           i.status AS status,
           i.period_start AS period_start,
           i.period_end AS period_end,
           i.issue_date AS issue_date,
           i.due_date AS due_date,
           i.total_cents AS total_cents,
           COALESCE((SELECT sum(a.amount_cents) FROM payment_applications a
                     WHERE a.invoice_id = i.id), 0) AS applied_cents,
           i.total_cents - COALESCE((SELECT sum(a.amount_cents) FROM payment_applications a
                     WHERE a.invoice_id = i.id), 0) AS outstanding_cents
    FROM invoices i
    """,
)

# The as-issued view is that view plus one column, so it is written as that view plus one
# column rather than as a second copy of twelve lines that has to be kept in step. The
# anchor is the last column of the base view; if it ever moves, the import fails instead of
# quietly producing a view without the new figure.
_OUTSTANDING_COLUMN = (
    "           i.total_cents - COALESCE((SELECT sum(a.amount_cents) FROM payment_applications a"
    "\n                     WHERE a.invoice_id = i.id), 0) AS outstanding_cents"
)
_AS_ISSUED_COLUMN = (
    ",\n           i.total_cents - COALESCE((SELECT sum(a.amount_cents) FROM invoice_adjustments a"
    "\n                     WHERE a.invoice_id = i.id), 0) AS as_issued_cents"
)
if _OUTSTANDING_COLUMN not in BALANCE_VIEW[0]:  # pragma: no cover - guards an edit
    raise RuntimeError("the balance view no longer ends with outstanding_cents")

BALANCE_VIEW_AS_ISSUED: tuple[str, ...] = (
    "DROP VIEW invoice_balances",
    BALANCE_VIEW[0].replace(_OUTSTANDING_COLUMN, _OUTSTANDING_COLUMN + _AS_ISSUED_COLUMN),
)


CPI_READINGS: tuple[str, ...] = (
    """
    CREATE TABLE cpi_readings (
        effective_date TEXT PRIMARY KEY,
        change_bp INTEGER NOT NULL CHECK (change_bp BETWEEN -10000 AND 10000),
        source TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
)


OWNER_DISTRIBUTIONS: tuple[str, ...] = (
    """
    CREATE TABLE owner_distributions (
        id INTEGER PRIMARY KEY,
        property_code TEXT NOT NULL REFERENCES properties (code) ON DELETE RESTRICT,
        period_start TEXT NOT NULL,
        period_end TEXT NOT NULL,
        collected_cents INTEGER NOT NULL CHECK (collected_cents >= 0),
        management_fee_cents INTEGER NOT NULL CHECK (management_fee_cents >= 0),
        reserve_cents INTEGER NOT NULL CHECK (reserve_cents >= 0),
        distributed_cents INTEGER NOT NULL CHECK (distributed_cents > 0),
        reversed_on TEXT,
        reversal_reason TEXT,
        created_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX idx_owner_distributions_property "
    "ON owner_distributions (property_code, period_start)",
    # One live distribution per property per period. A reversal is not a delete, so the
    # partial index is what stops a second one being paid while the first still stands.
    "CREATE UNIQUE INDEX idx_owner_distributions_live "
    "ON owner_distributions (property_code, period_start, period_end) "
    "WHERE reversed_on IS NULL",
)

# A write-off is the loss the ledger has to show without pretending the bill was wrong. The
# debt leaves what is owed; the bill keeps what it billed. So the row lives on its own table
# and the balance view subtracts it, which is why every report that reads the view follows
# without being told.
WRITE_OFFS: tuple[str, ...] = (
    """
    CREATE TABLE write_offs (
        id INTEGER PRIMARY KEY,
        invoice_id INTEGER NOT NULL REFERENCES invoices (id) ON DELETE CASCADE,
        amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
        reason TEXT NOT NULL,
        actor TEXT NOT NULL,
        occurred_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX idx_write_offs_invoice ON write_offs (invoice_id)",
    "CREATE INDEX idx_write_offs_occurred ON write_offs (occurred_at)",
)

_WRITE_OFF_SUBTRACTION = (
    "\n           - COALESCE((SELECT sum(w.amount_cents) FROM write_offs w"
    "\n                     WHERE w.invoice_id = i.id), 0) AS outstanding_cents"
)
_WITH_WRITE_OFFS = BALANCE_VIEW_AS_ISSUED[1].replace(
    _OUTSTANDING_COLUMN + _AS_ISSUED_COLUMN,
    _OUTSTANDING_COLUMN.replace(" AS outstanding_cents", "")
    + _WRITE_OFF_SUBTRACTION
    + _AS_ISSUED_COLUMN,
)
if BALANCE_VIEW_AS_ISSUED[1] == _WITH_WRITE_OFFS:  # pragma: no cover - guards an edit
    raise RuntimeError("the balance view no longer ends with outstanding_cents and as_issued")

WRITE_OFFS_VIEW: tuple[str, ...] = ("DROP VIEW invoice_balances", _WITH_WRITE_OFFS)

# A write-off is a judgement, and judgements get reversed when the money turns up. The
# reversal is recorded on the row it reverses rather than deleting it, so the loss and its
# recovery both stay in the history, and the view only subtracts the write-offs that stand.
WRITE_OFF_REVERSAL: tuple[str, ...] = (
    "ALTER TABLE write_offs ADD COLUMN reversed_on TEXT",
    "ALTER TABLE write_offs ADD COLUMN reversal_reason TEXT",
)

_LIVE_WRITE_OFF_QUERY = (
    "(SELECT sum(w.amount_cents) FROM write_offs w\n                     WHERE w.invoice_id = i.id)"
)
_LIVE_WRITE_OFF_QUERY_REVERSED = (
    "(SELECT sum(w.amount_cents) FROM write_offs w"
    "\n                     WHERE w.invoice_id = i.id AND w.reversed_on IS NULL)"
)
_WITH_REVERSALS = _WITH_WRITE_OFFS.replace(_LIVE_WRITE_OFF_QUERY, _LIVE_WRITE_OFF_QUERY_REVERSED)
if _WITH_REVERSALS == _WITH_WRITE_OFFS:  # pragma: no cover - guards an edit
    raise RuntimeError("the balance view no longer subtracts the write-offs as one subquery")

WRITE_OFF_REVERSAL_VIEW: tuple[str, ...] = ("DROP VIEW invoice_balances", _WITH_REVERSALS)


# What the year was expected to cost. Tenants are billed CAM on estimates taken from this
# figure and reconciled to the actual, so a pool without one cannot answer whether the year
# went over.
CAM_BUDGET: tuple[str, ...] = ("ALTER TABLE cam_pools ADD COLUMN budget_cents INTEGER",)


# Money that came in and went back out. A refund is not a reversal: the payment arrived, sat
# unapplied, and was returned, so the payment stays in the history and the refund is its own
# row. What the portfolio still holds is the unapplied remainder less what it gave back.
PAYMENT_REFUNDS: tuple[str, ...] = (
    """
    CREATE TABLE payment_refunds (
        id INTEGER PRIMARY KEY,
        payment_id INTEGER NOT NULL REFERENCES payments (id) ON DELETE CASCADE,
        amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
        reason TEXT NOT NULL,
        actor TEXT NOT NULL,
        occurred_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX idx_payment_refunds_payment ON payment_refunds (payment_id)",
)

# NULL leaves existing leases on the configured default. Zero is an explicit rate.
LEASE_TAX_RATE: tuple[str, ...] = (
    "ALTER TABLE leases ADD COLUMN tax_rate_bp INTEGER CHECK (tax_rate_bp BETWEEN 0 AND 10000)",
)
