from __future__ import annotations

from datetime import timedelta

from app.services.reconciliation_service import run_reconciliation
from paysim_simulator import simulate_psp_transactions


def test_reconciliation_accuracy_with_paysim(conn):
    txns = simulate_psp_transactions("data/paysim_sample.csv", n=100, lag_range=(0, 0), noise_ratio=0.05, seed=42, conn=conn)
    min_date = min(txn.txn_date.date() for txn in txns)
    max_date = max(txn.txn_date.date() for txn in txns) + timedelta(days=1)
    summary = run_reconciliation(conn, min_date, max_date, "VCB")

    assert summary.total > 0
    assert summary.matched / summary.total >= 0.90, f"Match rate {summary.matched / summary.total:.1%} below 90% threshold"
    assert summary.partial / summary.total <= 0.08
