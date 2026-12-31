"""Migration 25 gives percentage rent its own day and keeps what sales were before a correction.

A rent bill belongs to the month it covers. A percentage rent bill covers a whole lease year and
is raised when the sales are known, so it belongs to the day it was raised.
"""

PERCENTAGE_DATES = (
    "DROP VIEW dated_invoices",
    """
    CREATE VIEW dated_invoices AS
    SELECT p.*, CASE WHEN p.replaces IS NULL AND NOT p.is_percentage
                     THEN p.period_start ELSE p.issue_date END AS posting_day
    FROM (
        SELECT i.*, d.replaces, d.issued_on, d.voided_on,
               EXISTS (SELECT 1 FROM invoice_lines l WHERE l.invoice_id = i.id
                       AND l.source = 'percentage_rent') AS is_percentage
        FROM invoices i LEFT JOIN invoice_dates d ON d.invoice_id = i.id
    ) p
    """,
    """
    CREATE TABLE sales_corrections (
        id INTEGER PRIMARY KEY,
        sales_report_id INTEGER NOT NULL REFERENCES sales_reports (id) ON DELETE CASCADE,
        previous_cents INTEGER NOT NULL CHECK (previous_cents >= 0),
        corrected_cents INTEGER NOT NULL CHECK (corrected_cents >= 0),
        reason TEXT NOT NULL,
        corrected_on TEXT NOT NULL,
        created_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX idx_sales_corrections_report ON sales_corrections (sales_report_id)",
)
