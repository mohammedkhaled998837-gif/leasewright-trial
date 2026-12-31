"""Dated money for reports.

The issue date belongs to the document. For reports by service period the first
bill uses its covered month. Percentage rent covers a lease year and uses the day
it was raised. A replacement and every subsequent movement have
their own posting day. Amounts are signed within each account (bill, cash,
application, loss). A release preserves both the original match and its return.

A bill counts from its issue. A draft, and a draft thrown away before it was sent, never
moved money, so neither has a movement or a balance. ``documents`` still lists them under
their own status for the checks that look for unsent or missing bills.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from datetime import date
from typing import Any

from leasewright.db.connection import Database

_EVENTS = """
WITH cutoff(day,monthly) AS (VALUES (?,?)),
base AS (
    SELECT i.*, b.as_issued_cents, coalesce((
        SELECT sum(amount_cents) FROM invoice_lines
        WHERE invoice_id=i.id AND taxable=1),0) AS taxable_cents,
        i.status != 'draft' AND NOT (i.status='void' AND i.issued_on IS NULL
            AND i.voided_on IS NOT NULL) AS was_issued
    FROM dated_invoices i JOIN invoice_balances b ON b.invoice_id=i.id
),
matches AS (
    SELECT payment_id,invoice_id,sum(amount_cents) AS amount_cents,applied_on,recorded_at
    FROM (
        SELECT payment_id,invoice_id,amount_cents,applied_on,recorded_at FROM payment_applications
        UNION ALL
        SELECT payment_id,invoice_id,amount_cents,applied_on,recorded_at FROM released_applications
    ) GROUP BY payment_id,invoice_id,applied_on,recorded_at
),
events(account,kind,day,invoice_id,payment_id,ref,amount_cents,taxable_cents,tax_cents,
       reason,recorded_at) AS (
    SELECT 'bill','invoice',issue_date,id,NULL,id,as_issued_cents,taxable_cents,tax_cents,
           'invoice',created_at FROM base
    UNION ALL
    SELECT 'bill',CASE WHEN source='late_fee' THEN 'late fee' WHEN amount_cents<0
           THEN 'credit note' ELSE 'correction' END,
           posted_on,invoice_id,NULL,id,amount_cents,taxable_cents,tax_cents,reason,created_at
    FROM invoice_adjustments
    UNION ALL
    SELECT 'bill','void',i.voided_on,i.id,NULL,i.id,-i.total_cents,
           -i.taxable_cents-coalesce(sum(a.taxable_cents),0),
           -i.tax_cents-coalesce(sum(a.tax_cents),0),'void',i.voided_on
    FROM base i LEFT JOIN invoice_adjustments a ON i.id=a.invoice_id
    WHERE i.status='void' GROUP BY i.id
    UNION ALL
    SELECT 'cash','payment',received_on,NULL,id,id,amount_cents,0,0,method,created_at FROM payments
    UNION ALL
    SELECT 'cash','reversal',substr(reversed_on,1,10),NULL,id,id,-amount_cents,0,0,
           reversal_reason,reversed_on FROM payments WHERE reversed_on IS NOT NULL
    UNION ALL
    SELECT 'cash','refund',substr(occurred_at,1,10),NULL,payment_id,id,-amount_cents,0,0,
           reason,occurred_at FROM payment_refunds
    UNION ALL
    SELECT 'application','apply',applied_on,invoice_id,payment_id,NULL,amount_cents,0,0,
           'applied',recorded_at FROM matches
    UNION ALL
    SELECT 'application','release',released_on,invoice_id,payment_id,id,-amount_cents,0,0,
           'released',released_on FROM released_applications
    UNION ALL
    SELECT 'loss','write-off',substr(occurred_at,1,10),invoice_id,NULL,id,amount_cents,0,0,
           reason,occurred_at FROM write_offs
    UNION ALL
    SELECT 'loss','write-off reversed',substr(reversed_on,1,10),invoice_id,NULL,id,
           -amount_cents,0,0,reversal_reason,reversed_on
    FROM write_offs WHERE reversed_on IS NOT NULL
),
movements AS (
    SELECT e.*, coalesce(i.lease_id,p.lease_id) AS lease_id, i.number,
           CASE WHEN e.kind='invoice' THEN i.posting_day ELSE e.day END AS posting_day
    FROM events e LEFT JOIN base i ON i.id=e.invoice_id
    LEFT JOIN payments p ON p.id=e.payment_id
    WHERE e.invoice_id IS NULL OR i.was_issued
),
through_day AS (
    SELECT * FROM movements WHERE day <= (SELECT day FROM cutoff)
),
billings AS (
    SELECT * FROM movements WHERE account='bill'
),
"""

# The two bases are kept separate. An invoice-level adjustment has no charge
# code. Giving it a separate row avoids assigning a credit to an arbitrary line.
_LINES = """
line_changes AS (
    SELECT invoice_id,kind,day,posting_day,ref,reason,taxable_cents,
           amount_cents-tax_cents-taxable_cents AS exempt_cents
    FROM billings WHERE kind NOT IN ('invoice','void')
    UNION ALL
    SELECT a.invoice_id,'void',v.day,v.day,a.ref,a.reason,-a.taxable_cents,
           -(a.amount_cents-a.tax_cents-a.taxable_cents)
    FROM billings v JOIN billings a USING(invoice_id)
    WHERE v.kind='void' AND a.kind NOT IN ('invoice','void')
),
codes AS (
    SELECT id,code,name,kind FROM charge_codes
    UNION ALL SELECT NULL,'ADJUSTMENT','Invoice adjustment','adjustment'
),
posting_lines AS (
    SELECT il.id,il.invoice_id,il.charge_code_id,il.description,il.period_start,il.period_end,
           il.amount_cents * CASE WHEN m.kind='void' THEN -1 ELSE 1 END AS amount_cents,
           il.taxable,m.kind,m.day,m.posting_day,
           CASE WHEN m.kind='invoice' AND i.replaces IS NULL AND NOT i.is_percentage
                THEN il.period_start
                ELSE m.posting_day END AS line_day
    FROM invoice_lines il JOIN billings m ON m.invoice_id=il.invoice_id
    JOIN base i ON i.id=il.invoice_id WHERE m.kind IN ('invoice','void')
    UNION ALL
    SELECT ref,invoice_id,NULL,reason,day,day,taxable_cents,1,kind,day,posting_day,posting_day
    FROM line_changes WHERE taxable_cents != 0
    UNION ALL
    SELECT ref,invoice_id,NULL,reason,day,day,exempt_cents,0,kind,day,posting_day,posting_day
    FROM line_changes WHERE exempt_cents != 0
),
"""

_BALANCES = """
sums AS (
    SELECT invoice_id,
           sum(CASE WHEN account='bill' THEN m.amount_cents ELSE 0 END) AS billed,
           sum(CASE WHEN account='application' THEN amount_cents ELSE 0 END) AS paid,
           sum(CASE WHEN account='loss' THEN amount_cents ELSE 0 END) AS lost,
           max(kind='void') AS voided
    FROM through_day m JOIN base i ON i.id=m.invoice_id
    WHERE NOT (SELECT monthly FROM cutoff)
       OR substr(m.day,1,7)<=substr(i.posting_day,1,7)
    GROUP BY invoice_id
),
balances AS (
    SELECT i.id AS invoice_id,i.number,i.lease_id,i.period_start,i.period_end,i.due_date,
           i.issue_date,s.billed AS total_cents,s.paid AS applied_cents,
           s.billed-s.paid-s.lost AS outstanding_cents,
           CASE WHEN s.voided THEN 'void'
                WHEN i.issued_on IS NULL AND EXISTS (
                             SELECT 1 FROM audit_log a WHERE a.entity='invoice'
                             AND a.entity_id=cast(i.id AS TEXT) AND a.action='invoice.paid'
                             AND substr(a.occurred_at,1,10)<=(SELECT day FROM cutoff))
                     THEN 'paid'
                WHEN s.billed=s.paid THEN 'paid'  WHEN s.paid>0 THEN 'part_paid'
                ELSE 'issued' END AS status
    FROM base i JOIN sums s ON s.invoice_id=i.id
    WHERE i.issue_date <= (SELECT day FROM cutoff)
),
adjustments AS (
    SELECT * FROM events WHERE account='bill' AND kind NOT IN ('invoice','void')
    AND day <= (SELECT day FROM cutoff)
),
documents AS (
    SELECT b.invoice_id AS id,b.number,b.lease_id,b.status,b.period_start,b.period_end,
           b.issue_date,b.due_date,b.total_cents,i.subtotal_cents,i.tax_cents,i.cam_pool_id,i.is_percentage
    FROM balances b JOIN base i ON i.id=b.invoice_id
    UNION ALL
    SELECT i.id,i.number,i.lease_id,
           CASE WHEN i.voided_on <= (SELECT day FROM cutoff) THEN 'void' ELSE 'draft' END,
           i.period_start,i.period_end,i.issue_date,i.due_date,
           i.as_issued_cents+coalesce((
               SELECT sum(a.amount_cents) FROM adjustments a WHERE a.invoice_id=i.id),0),
           i.subtotal_cents,i.tax_cents,i.cam_pool_id,i.is_percentage
    FROM base i WHERE NOT i.was_issued AND i.issue_date <= (SELECT day FROM cutoff)
),
matched AS (
    SELECT payment_id,invoice_id,sum(amount_cents) AS amount_cents
    FROM through_day WHERE account='application'
    GROUP BY payment_id,invoice_id HAVING sum(amount_cents)>0
),
increments AS (
    SELECT b.invoice_id,b.due_date,m.amount_cents,m.ref,m.day,
           CASE WHEN m.kind='invoice' THEN b.due_date ELSE max(m.day,b.due_date) END AS due
    FROM balances b JOIN through_day m USING(invoice_id)
    WHERE m.account='bill' AND m.amount_cents>0 AND b.outstanding_cents>0
),
portions AS (
    SELECT *,coalesce(sum(amount_cents) OVER (
        PARTITION BY invoice_id ORDER BY due DESC,day DESC,ref DESC
        ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING),0) AS newer
    FROM increments
),
aged AS (
    SELECT b.invoice_id,b.number,b.lease_id,b.period_start,b.period_end,b.status,
           p.due AS due_date,
           sum(min(p.amount_cents,b.outstanding_cents-p.newer)) AS outstanding_cents
    FROM balances b JOIN portions p USING(invoice_id)
    WHERE b.outstanding_cents>p.newer GROUP BY b.invoice_id,p.due
),
cash AS (
    SELECT payment_id,sum(CASE WHEN account='cash' THEN amount_cents
                              ELSE -amount_cents END) AS unapplied_cents
    FROM through_day WHERE payment_id IS NOT NULL GROUP BY payment_id
)
"""


def movements(
    database: Database,
    sql: str = "SELECT * FROM through_day ORDER BY day,ref",
    parameters: Sequence[Any] = (),
    *,
    through: date = date.max,
    monthly: bool = False,
) -> list[sqlite3.Row]:
    """Read signed events or a fixed projection in one SQLite snapshot.

    A register spanning several months closes each invoice at the earlier
    of the end of its posting month and the report cutoff.
    """
    return database.query(
        _EVENTS + _LINES + _BALANCES + sql, (through.isoformat(), monthly, *parameters)
    )
