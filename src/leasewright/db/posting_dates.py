"""Migration 24 keeps covered periods intact and preserves released applications."""

from leasewright.db.migration_sql import WRITE_OFF_REVERSAL_VIEW

POSTING_DATES = (
    "DROP VIEW invoice_balances",
    """
    CREATE TABLE dated_invoices (
        id INTEGER PRIMARY KEY, number TEXT NOT NULL UNIQUE,
        lease_id INTEGER NOT NULL REFERENCES leases(id) ON DELETE RESTRICT,
        period_start TEXT NOT NULL, period_end TEXT NOT NULL,
        issue_date TEXT NOT NULL, due_date TEXT NOT NULL, status TEXT NOT NULL,
        subtotal_cents INTEGER NOT NULL, tax_cents INTEGER NOT NULL, total_cents INTEGER NOT NULL,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
    )
    """,
    "INSERT INTO dated_invoices SELECT * FROM invoices",
    "DROP TABLE invoices",
    "ALTER TABLE dated_invoices RENAME TO invoices",
    """
    CREATE TABLE invoice_dates (
        invoice_id INTEGER PRIMARY KEY REFERENCES invoices(id) ON DELETE CASCADE,
        replaces TEXT REFERENCES invoices(number), issued_on TEXT, voided_on TEXT
    )
    """,
    """
    INSERT INTO invoice_dates
    SELECT i.id, NULL,
           (SELECT substr(occurred_at,1,10) FROM audit_log
            WHERE entity='invoice' AND entity_id=CAST(i.id AS TEXT)
              AND action='invoice.issued' ORDER BY id LIMIT 1),
           (SELECT substr(occurred_at,1,10) FROM audit_log
            WHERE entity='invoice' AND entity_id=CAST(i.id AS TEXT)
              AND action='invoice.void' ORDER BY id LIMIT 1)
    FROM invoices i
    """,
    """
    CREATE VIEW dated_invoices AS
    SELECT i.*, d.replaces,d.issued_on,d.voided_on,
           CASE WHEN d.replaces IS NULL THEN i.period_start ELSE i.issue_date END AS posting_day
    FROM invoices i LEFT JOIN invoice_dates d ON d.invoice_id=i.id
    """,
    "CREATE INDEX idx_invoices_lease ON invoices (lease_id, status)",
    "CREATE UNIQUE INDEX live_period ON invoices(lease_id,period_start,period_end) "
    "WHERE status != 'void'",
    WRITE_OFF_REVERSAL_VIEW[-1],
    "ALTER TABLE invoice_lines ADD COLUMN monthly_cents INTEGER",
    "ALTER TABLE invoice_lines ADD COLUMN fixed_charge INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE payment_applications ADD COLUMN recorded_at TEXT",
    """
    CREATE TABLE released_applications (
        id INTEGER PRIMARY KEY,
        payment_id INTEGER NOT NULL REFERENCES payments(id),
        invoice_id INTEGER NOT NULL REFERENCES invoices(id),
        amount_cents INTEGER NOT NULL CHECK(amount_cents > 0),
        applied_on TEXT, released_on TEXT NOT NULL, recorded_at TEXT
    )
    """,
    # Earlier versions deleted matches. A surviving match already carries its real day.
    # Replay only the missing amounts, in order, using the audit day for deleted matches.
    """
    WITH events AS (
        SELECT a.id, CAST(a.entity_id AS INTEGER) AS payment_id,
               json_extract(j.value,'$.invoice_id') AS invoice_id,
               json_extract(j.value,'$.amount_cents') AS cents, a.occurred_at AS stamp
        FROM audit_log a, json_each(a.details,'$.applications') j
        WHERE a.action='payment.apply' AND a.entity='payment'
    ), matches AS (
        SELECT *, sum(cents) OVER (
            PARTITION BY payment_id,invoice_id ORDER BY id
        ) AS upper_bound FROM events
    ), undone AS (
        SELECT id, CAST(entity_id AS INTEGER) AS payment_id,
               json_extract(details,'$.invoice_id') AS invoice_id,
               json_extract(details,'$.amount_cents') AS cents, occurred_at AS stamp
        FROM audit_log WHERE action='payment.unapply' AND entity='payment'
    ), releases AS (
        SELECT *, sum(cents) OVER (
            PARTITION BY payment_id,invoice_id ORDER BY id
        ) AS upper_bound FROM undone
        UNION ALL
        SELECT NULL, m.payment_id, m.invoice_id, sum(m.cents) - COALESCE(
            (SELECT sum(u.cents) FROM undone u WHERE u.payment_id=m.payment_id
              AND u.invoice_id=m.invoice_id),0), p.reversed_on, sum(m.cents)
        FROM matches m JOIN payments p ON p.id=m.payment_id
        WHERE p.reversed_on IS NOT NULL GROUP BY m.payment_id,m.invoice_id
    )
    INSERT INTO released_applications(payment_id,invoice_id,amount_cents,
                                      applied_on,released_on,recorded_at)
    SELECT r.payment_id, r.invoice_id,
           min(r.upper_bound,m.upper_bound)-max(r.upper_bound-r.cents,m.upper_bound-m.cents),
           substr(m.stamp,1,10),substr(r.stamp,1,10),m.stamp
    FROM releases r JOIN matches m USING(payment_id,invoice_id)
    WHERE min(r.upper_bound,m.upper_bound)>max(r.upper_bound-r.cents,m.upper_bound-m.cents)
    """,
    "ALTER TABLE invoice_adjustments ADD COLUMN posted_on TEXT",
    "UPDATE invoice_adjustments SET posted_on=substr(created_at,1,10)",
)
