"""Dated occupancy and separate CAM bills.

The contractual end stays on the lease for notices and schedule construction.
last_day is the final day held, inclusive. through_date makes open terms
comparable in a BETWEEN predicate. A cancelled draft never held a unit.
"""

DATED_TENANCIES = (
    "ALTER TABLE invoices ADD COLUMN cam_pool_id INTEGER REFERENCES cam_pools(id)",
    "DROP INDEX live_period",
    "CREATE UNIQUE INDEX live_period ON invoices(lease_id,period_start,period_end,"
    "coalesce(cam_pool_id,0)) WHERE status != 'void'",
    """
    CREATE VIEW tenancies AS
    SELECT t.*, coalesce(last_day, '9999-12-31') AS through_date
    FROM (
        SELECT l.*, CASE
            WHEN terminated_on IS NOT NULL THEN terminated_on
            WHEN status='holdover' THEN NULL
            WHEN status='expired' AND EXISTS (
                SELECT 1 FROM audit_log a WHERE a.entity='lease'
                AND a.entity_id=cast(l.id AS TEXT) AND a.action='lease.holdover'
            ) THEN max(end_date,date((
                SELECT substr(a.occurred_at,1,10) FROM audit_log a WHERE a.entity='lease'
                AND a.entity_id=cast(l.id AS TEXT) AND a.action='lease.expired'
                ORDER BY a.id DESC LIMIT 1
            ),'-1 day'))
            ELSE end_date END AS last_day
        FROM leases l
        WHERE status!='draft' AND NOT EXISTS (
            SELECT 1 FROM audit_log a WHERE a.entity='lease'
            AND a.entity_id=cast(l.id AS TEXT) AND a.action='lease.cancel'
        )
    ) t
    """,
    """
    CREATE TABLE unit_transitions (
        unit_id INTEGER NOT NULL REFERENCES units(id) ON DELETE CASCADE,
        effective_on TEXT NOT NULL,
        previous_status TEXT,
        target_status TEXT NOT NULL,
        PRIMARY KEY(unit_id,effective_on)
    )
    """,
    # A voided true-up bill has to be replaceable, so a lease may carry several per pool.
    """
    CREATE TABLE cam_true_ups_kept (
        id INTEGER PRIMARY KEY,
        pool_id INTEGER NOT NULL REFERENCES cam_pools (id) ON DELETE CASCADE,
        lease_id INTEGER NOT NULL REFERENCES leases (id) ON DELETE CASCADE,
        invoice_id INTEGER NOT NULL REFERENCES invoices (id) ON DELETE RESTRICT,
        amount_cents INTEGER NOT NULL,
        applied_on TEXT NOT NULL,
        created_at TEXT NOT NULL
    )
    """,
    "INSERT INTO cam_true_ups_kept SELECT id,pool_id,lease_id,invoice_id,amount_cents,"
    "applied_on,created_at FROM cam_true_ups",
    "DROP TABLE cam_true_ups",
    "ALTER TABLE cam_true_ups_kept RENAME TO cam_true_ups",
    "CREATE INDEX idx_cam_true_ups_pool ON cam_true_ups (pool_id, lease_id)",
    "CREATE INDEX idx_cam_true_ups_invoice ON cam_true_ups (invoice_id)",
    "CREATE INDEX pending_unit_changes ON unit_transitions(effective_on) "
    "WHERE previous_status IS NULL",
    """
    INSERT OR IGNORE INTO unit_transitions(unit_id,effective_on,target_status)
    SELECT t.unit_id,t.terminated_on,'vacant' FROM tenancies t JOIN units u ON u.id=t.unit_id
    WHERE t.terminated_on IS NOT NULL AND u.updated_at<=t.updated_at AND EXISTS (
        SELECT 1 FROM audit_log a WHERE a.entity='lease' AND a.entity_id=cast(t.id AS TEXT)
        AND a.action='lease.terminate')
    """,
)
