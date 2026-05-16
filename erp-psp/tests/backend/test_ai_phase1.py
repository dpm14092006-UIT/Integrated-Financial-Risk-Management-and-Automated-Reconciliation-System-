"""Phase 1 AI engine tests — Inline scoring, per-entity velocity, smurfing.

Tests cho 4 cải tiến critical:
- A1: Inline pre-screen + scoring trên POST /transactions
- A2: Per-entity velocity rules (account/merchant scoped)
- A3: Smurfing & Structuring detectors
- A4: Aggregates computed by backend (no DATABASE_PATH drift)
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest

from app.services.pre_screening_service import _check_velocity
from app.services.risk_service import _compute_runtime_aggregates


# ─────────────────────────────────────────────────────────────────────────────
# A2 — Per-entity velocity tests
# ─────────────────────────────────────────────────────────────────────────────

class TestPerAccountVelocity:
    def test_account_with_10_txns_in_1h_flagged(self, conn):
        """Same counterparty_account → ≥10 txn in 1h triggers VELOCITY_ACCOUNT_1H_HIGH."""
        account = f"ACC-VEL-{uuid4().hex[:6]}"
        now = datetime.now(timezone.utc)
        for i in range(11):
            conn.execute(
                """INSERT INTO transactions
                   (id, txn_ref, txn_date, amount, currency, channel, direction,
                    counterparty_bank, counterparty_account, transaction_status, created_at)
                   VALUES (?, ?, ?, 1000000, 'VND', 'FIAT', 'INBOUND', 'VCB', ?, 'POSTED', ?)""",
                [str(uuid4()), f"REF-{i}-{uuid4().hex[:4]}",
                 now - timedelta(minutes=i*5), account, now],
            )
        flags = _check_velocity(
            conn, txn_ref="NEW", amount=Decimal("1000000"), currency="VND",
            counterparty_account=account, merchant_code=None,
        )
        assert "VELOCITY_ACCOUNT_1H_HIGH" in flags

    def test_account_with_5_txns_in_1h_not_flagged(self, conn):
        account = f"ACC-LOW-{uuid4().hex[:6]}"
        now = datetime.now(timezone.utc)
        for i in range(5):
            conn.execute(
                """INSERT INTO transactions
                   (id, txn_ref, txn_date, amount, currency, channel, direction,
                    counterparty_bank, counterparty_account, transaction_status, created_at)
                   VALUES (?, ?, ?, 100000, 'VND', 'FIAT', 'INBOUND', 'VCB', ?, 'POSTED', ?)""",
                [str(uuid4()), f"LOWREF-{i}-{uuid4().hex[:4]}",
                 now - timedelta(minutes=i*10), account, now],
            )
        flags = _check_velocity(
            conn, txn_ref="NEW", amount=Decimal("100000"), currency="VND",
            counterparty_account=account, merchant_code=None,
        )
        assert "VELOCITY_ACCOUNT_1H_HIGH" not in flags

    def test_account_volume_5b_24h_flagged(self, conn):
        """Per-account 24h volume ≥5B VND → VELOCITY_ACCOUNT_24H_VOLUME_HIGH."""
        account = f"ACC-VOL-{uuid4().hex[:6]}"
        now = datetime.now(timezone.utc)
        # 6 × 1B VND = 6B total
        for i in range(6):
            conn.execute(
                """INSERT INTO transactions
                   (id, txn_ref, txn_date, amount, currency, channel, direction,
                    counterparty_bank, counterparty_account, transaction_status, created_at)
                   VALUES (?, ?, ?, 1000000000, 'VND', 'FIAT', 'INBOUND', 'VCB', ?, 'POSTED', ?)""",
                [str(uuid4()), f"VOLREF-{i}-{uuid4().hex[:4]}",
                 now - timedelta(hours=i*3), account, now],
            )
        flags = _check_velocity(
            conn, txn_ref="NEW", amount=Decimal("1000000"), currency="VND",
            counterparty_account=account, merchant_code=None,
        )
        assert "VELOCITY_ACCOUNT_24H_VOLUME_HIGH" in flags


class TestPerMerchantVelocity:
    def test_merchant_volume_10b_24h_flagged(self, conn):
        now = datetime.now(timezone.utc)
        for i in range(12):
            conn.execute(
                """INSERT INTO transactions
                   (id, txn_ref, txn_date, amount, currency, channel, direction,
                    counterparty_bank, counterparty_account, merchant_code,
                    transaction_status, created_at)
                   VALUES (?, ?, ?, 1000000000, 'VND', 'FIAT', 'INBOUND', 'VCB',
                           ?, 'MRC001', 'POSTED', ?)""",
                [str(uuid4()), f"MRCREF-{i}-{uuid4().hex[:4]}",
                 now - timedelta(hours=i), f"acc-{i}", now],
            )
        flags = _check_velocity(
            conn, txn_ref="NEW", amount=Decimal("1000000"), currency="VND",
            counterparty_account="acc-x", merchant_code="MRC001",
        )
        assert "VELOCITY_MERCHANT_24H_VOLUME_HIGH" in flags


# ─────────────────────────────────────────────────────────────────────────────
# A3 — Smurfing & Structuring tests
# ─────────────────────────────────────────────────────────────────────────────

class TestStructuringDetector:
    def test_3_txn_near_ctr_threshold_flagged(self, conn):
        """3+ txn 250M-299M VND trên cùng account trong 24h → STRUCTURING_DETECTED."""
        account = f"ACC-STR-{uuid4().hex[:6]}"
        now = datetime.now(timezone.utc)
        for amt in [280_000_000, 290_000_000, 270_000_000]:
            conn.execute(
                """INSERT INTO transactions
                   (id, txn_ref, txn_date, amount, currency, channel, direction,
                    counterparty_bank, counterparty_account, transaction_status, created_at)
                   VALUES (?, ?, ?, ?, 'VND', 'FIAT', 'INBOUND', 'VCB', ?, 'POSTED', ?)""",
                [str(uuid4()), f"STRREF-{uuid4().hex[:6]}",
                 now - timedelta(hours=2), amt, account, now],
            )
        # New small txn on same account → triggers structuring detector
        flags = _check_velocity(
            conn, txn_ref="NEW", amount=Decimal("285000000"), currency="VND",
            counterparty_account=account, merchant_code=None,
        )
        assert "STRUCTURING_DETECTED" in flags

    def test_amount_above_ctr_threshold_not_structuring(self, conn):
        """Amount ≥300M VND không phải structuring (đã trên CTR threshold)."""
        account = f"ACC-NOTSTR-{uuid4().hex[:6]}"
        flags = _check_velocity(
            conn, txn_ref="NEW", amount=Decimal("500000000"), currency="VND",
            counterparty_account=account, merchant_code=None,
        )
        assert "STRUCTURING_DETECTED" not in flags

    def test_single_near_threshold_not_structuring(self, conn):
        """1 txn near threshold không đủ — phải ≥3 trong 24h."""
        account = f"ACC-SOLO-{uuid4().hex[:6]}"
        now = datetime.now(timezone.utc)
        conn.execute(
            """INSERT INTO transactions
               (id, txn_ref, txn_date, amount, currency, channel, direction,
                counterparty_bank, counterparty_account, transaction_status, created_at)
               VALUES (?, ?, ?, 280000000, 'VND', 'FIAT', 'INBOUND', 'VCB', ?, 'POSTED', ?)""",
            [str(uuid4()), f"SOLOREF-{uuid4().hex[:6]}",
             now - timedelta(hours=2), account, now],
        )
        flags = _check_velocity(
            conn, txn_ref="NEW", amount=Decimal("285000000"), currency="VND",
            counterparty_account=account, merchant_code=None,
        )
        assert "STRUCTURING_DETECTED" not in flags


# ─────────────────────────────────────────────────────────────────────────────
# A4 — Backend computes aggregates (single source of truth)
# ─────────────────────────────────────────────────────────────────────────────

class TestBackendAggregates:
    def test_empty_db_returns_zero_aggregates(self, conn):
        """No txn history → all aggregates = 0 / defaults."""
        txn = {
            "counterparty_account": "NEW_ACC",
            "merchant_code": "NEW_MRC",
            "txn_date": "2026-05-15T10:00:00+00:00",
            "amount": 1_000_000.0,
            "counterparty_bank": "VCB",
        }
        aggs = _compute_runtime_aggregates(conn, txn)
        assert aggs["sender_activity"] == 0.0
        assert aggs["txn_count_1h"] == 0.0
        assert aggs["txn_count_24h"] == 0.0
        assert aggs["circular_flag"] == 0.0

    def test_aggregates_count_real_history(self, conn):
        """Insert past txn → aggregates reflect history."""
        account = f"ACC-HIST-{uuid4().hex[:6]}"
        now = datetime.now(timezone.utc)
        # Insert 5 historical txn for this account
        for i in range(5):
            conn.execute(
                """INSERT INTO transactions
                   (id, txn_ref, txn_date, amount, currency, channel, direction,
                    counterparty_bank, counterparty_account, transaction_status, created_at)
                   VALUES (?, ?, ?, 5000000, 'VND', 'FIAT', 'INBOUND', 'VCB', ?, 'POSTED', ?)""",
                [str(uuid4()), f"HIST-{i}-{uuid4().hex[:4]}",
                 now - timedelta(hours=2), account, now],
            )
        txn = {
            "counterparty_account": account,
            "merchant_code": None,
            "txn_date": now.isoformat(),
            "amount": 5_000_000.0,
            "counterparty_bank": "VCB",
        }
        aggs = _compute_runtime_aggregates(conn, txn)
        # sender_activity counts all-time → log1p(5) ≈ 1.79
        assert aggs["sender_activity"] > 1.0
        # Bank VCB has been used many times globally
        assert aggs["bank_pair_freq"] > 0.0
        # sender_avg_log reflects historical avg
        assert aggs["sender_avg_log"] > 0.0

    def test_circular_flag_detected(self, conn):
        """Same account ↔ merchant ping-pong in 48h → circular_flag = 1.0"""
        account = f"ACC-CIRC-{uuid4().hex[:6]}"
        merchant = f"MRC-CIRC-{uuid4().hex[:6]}"
        now = datetime.now(timezone.utc)
        # Reverse direction transaction in past 48h: merchant=receiver,account=sender
        conn.execute(
            """INSERT INTO transactions
               (id, txn_ref, txn_date, amount, currency, channel, direction,
                counterparty_bank, counterparty_account, merchant_code,
                transaction_status, created_at)
               VALUES (?, ?, ?, 5000000, 'VND', 'FIAT', 'OUTBOUND', 'VCB',
                       ?, ?, 'POSTED', ?)""",
            [str(uuid4()), f"CIRC-{uuid4().hex[:6]}",
             now - timedelta(hours=24), account, merchant, now],
        )
        txn = {
            "counterparty_account": account,
            "merchant_code": merchant,
            "txn_date": now.isoformat(),
            "amount": 5_000_000.0,
            "counterparty_bank": "VCB",
        }
        aggs = _compute_runtime_aggregates(conn, txn)
        assert aggs["circular_flag"] == 1.0
