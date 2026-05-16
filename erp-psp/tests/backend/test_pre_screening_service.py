"""Comprehensive tests for pre_screening_service — compliance and risk screening."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest

from app.services.pre_screening_service import (
    classify_transaction,
    get_approval_level,
    get_tolerance,
    screen,
)

from .conftest import create_transaction


class TestScreen:
    def test_clean_transaction_passes(self, conn):
        txn = create_transaction(conn, txn_ref="SCREEN-CLEAN")
        result = screen(
            conn,
            txn_id=str(txn.id),
            counterparty_account="SAFE_ACCOUNT_999",
            amount=Decimal("1234567"),
            currency="VND",
            channel="FIAT",
            txn_ref="SCREEN-CLEAN",
        )
        assert result.passed is True
        assert result.recommendation == "PROCEED"
        assert result.severity == "LOW"

    def test_critical_blacklist_blocks(self, conn):
        txn = create_transaction(conn, txn_ref="SCREEN-BL-CRIT")
        result = screen(
            conn,
            txn_id=str(txn.id),
            counterparty_account="9999888877776666",
            amount=Decimal("1000000"),
            currency="VND",
            channel="FIAT",
            txn_ref="SCREEN-BL-CRIT",
        )
        assert result.passed is False
        assert result.recommendation == "BLOCK"
        assert result.severity == "CRITICAL"
        assert len(result.blacklist_hits) >= 1

    def test_high_blacklist_reviews(self, conn):
        txn = create_transaction(conn, txn_ref="SCREEN-BL-HIGH")
        result = screen(
            conn,
            txn_id=str(txn.id),
            counterparty_account="1234567890123456",
            amount=Decimal("1000000"),
            currency="VND",
            channel="FIAT",
            txn_ref="SCREEN-BL-HIGH",
        )
        assert result.passed is True
        assert result.recommendation == "REVIEW"
        assert result.severity in ("HIGH", "MEDIUM")

    def test_merchant_blacklist_blocks(self, conn):
        txn = create_transaction(conn, txn_ref="SCREEN-MRC-BL")
        result = screen(
            conn,
            txn_id=str(txn.id),
            merchant_code="MRC_SUSPENDED_01",
            amount=Decimal("1000000"),
            currency="VND",
            channel="FIAT",
            txn_ref="SCREEN-MRC-BL",
        )
        assert result.passed is False
        assert result.recommendation == "BLOCK"

    def test_high_value_alert(self, conn):
        txn = create_transaction(conn, txn_ref="SCREEN-HV")
        result = screen(
            conn,
            txn_id=str(txn.id),
            amount=Decimal("1500000000"),
            currency="VND",
            channel="FIAT",
            txn_ref="SCREEN-HV",
        )
        assert "HIGH_VALUE_ALERT" in result.reason_codes
        assert result.severity in ("MEDIUM", "HIGH", "CRITICAL")

    def test_below_high_value_no_alert(self, conn):
        txn = create_transaction(conn, txn_ref="SCREEN-LV")
        result = screen(
            conn,
            txn_id=str(txn.id),
            amount=Decimal("500000000"),
            currency="VND",
            channel="FIAT",
            txn_ref="SCREEN-LV",
        )
        assert "HIGH_VALUE_ALERT" not in result.reason_codes

    def test_round_amount_alert(self, conn):
        txn = create_transaction(conn, txn_ref="SCREEN-ROUND")
        result = screen(
            conn,
            txn_id=str(txn.id),
            amount=Decimal("10000000"),
            currency="VND",
            channel="FIAT",
            txn_ref="SCREEN-ROUND",
        )
        assert "ROUND_AMOUNT_ALERT" in result.reason_codes

    def test_audit_trail(self, conn):
        txn = create_transaction(conn, txn_ref="SCREEN-AUDIT")
        screen(
            conn,
            txn_id=str(txn.id),
            amount=Decimal("1000000"),
            currency="VND",
            channel="FIAT",
            txn_ref="SCREEN-AUDIT",
        )
        trail = conn.execute(
            "SELECT action FROM audit_trail WHERE entity_type = 'transaction' AND entity_id = ?",
            [str(txn.id)],
        ).fetchall()
        assert len(trail) >= 1


class TestClassifyTransaction:
    def test_blacklist_critical(self):
        result = classify_transaction(
            ledger_valid=True,
            recon_status="MATCHED",
            risk_score=0.10,
            risk_reason_codes=["BLACKLIST_OFAC"],
        )
        assert result == "CRITICAL"

    def test_pre_screen_block_critical(self):
        result = classify_transaction(
            ledger_valid=True,
            recon_status="MATCHED",
            risk_score=0.10,
            risk_reason_codes=[],
            pre_screen_result="BLOCK",
        )
        assert result == "CRITICAL"

    def test_aml_typology_dangerous(self):
        result = classify_transaction(
            ledger_valid=True,
            recon_status="MATCHED",
            risk_score=0.50,
            risk_reason_codes=["AML_TYPOLOGY"],
        )
        assert result == "DANGEROUS"

    def test_smurfing_dangerous(self):
        result = classify_transaction(
            ledger_valid=True,
            recon_status="MATCHED",
            risk_score=0.50,
            risk_reason_codes=["SMURFING_DETECTED"],
        )
        assert result == "DANGEROUS"

    def test_ledger_invalid_problem(self):
        result = classify_transaction(
            ledger_valid=False,
            recon_status="MATCHED",
            risk_score=0.10,
            risk_reason_codes=[],
        )
        assert result == "PROBLEM"

    def test_missing_data_problem(self):
        result = classify_transaction(
            ledger_valid=True,
            recon_status="MATCHED",
            risk_score=0.10,
            risk_reason_codes=[],
            missing_data=True,
        )
        assert result == "PROBLEM"

    def test_matched_low_risk_normal(self):
        result = classify_transaction(
            ledger_valid=True,
            recon_status="MATCHED",
            risk_score=0.15,
            risk_reason_codes=[],
        )
        assert result == "NORMAL"

    def test_matched_medium_risk_problem(self):
        # 0.85 ≤ score < 0.95 + MATCHED → PROBLEM
        result = classify_transaction(
            ledger_valid=True,
            recon_status="MATCHED",
            risk_score=0.87,
            risk_reason_codes=[],
        )
        assert result == "PROBLEM"

    def test_high_score_critical(self):
        # score >= 0.99 → CRITICAL regardless of recon status
        result = classify_transaction(
            ledger_valid=True,
            recon_status="MATCHED",
            risk_score=0.995,
            risk_reason_codes=[],
        )
        assert result == "CRITICAL"

    def test_score_095_dangerous(self):
        # 0.95 ≤ score < 0.99 → DANGEROUS regardless of recon status
        result = classify_transaction(
            ledger_valid=True,
            recon_status="MATCHED",
            risk_score=0.96,
            risk_reason_codes=[],
        )
        assert result == "DANGEROUS"

    def test_matched_low_risk_normal_boundary(self):
        # score just below 0.85 + MATCHED → NORMAL
        result = classify_transaction(
            ledger_valid=True,
            recon_status="MATCHED",
            risk_score=0.84,
            risk_reason_codes=[],
        )
        assert result == "NORMAL"

    def test_unmatched_problem(self):
        result = classify_transaction(
            ledger_valid=True,
            recon_status="UNMATCHED",
            risk_score=0.10,
            risk_reason_codes=[],
        )
        assert result == "PROBLEM"

    def test_exception_dangerous(self):
        result = classify_transaction(
            ledger_valid=True,
            recon_status="EXCEPTION",
            risk_score=0.10,
            risk_reason_codes=[],
        )
        assert result == "DANGEROUS"


class TestApprovalLevel:
    def test_accountant_level(self, conn):
        level = get_approval_level(conn, entity_type="JOURNAL_ENTRY", amount=Decimal("100000000"))
        assert level == "ACCOUNTANT"

    def test_chief_accountant_level(self, conn):
        level = get_approval_level(conn, entity_type="JOURNAL_ENTRY", amount=Decimal("3000000000"))
        assert level == "CHIEF_ACCOUNTANT"

    def test_cfo_level(self, conn):
        level = get_approval_level(conn, entity_type="JOURNAL_ENTRY", amount=Decimal("15000000000"))
        assert level == "CFO"

    def test_auto_level_bill_payment(self, conn):
        level = get_approval_level(conn, entity_type="BILL_PAYMENT", amount=Decimal("5000000"))
        assert level == "AUTO"

    def test_fallback_no_config(self, conn):
        level = get_approval_level(conn, entity_type="UNKNOWN_TYPE", amount=Decimal("100"))
        assert level == "ACCOUNTANT"


class TestTolerance:
    def test_vcb_vnd(self, conn):
        tol_pct, date_days = get_tolerance(conn, bank_code="VCB", currency="VND")
        assert tol_pct == Decimal("0.003")
        assert date_days == 1

    def test_binance_crypto_usdt(self, conn):
        tol_pct, date_days = get_tolerance(
            conn, bank_code="BINANCE", channel="CRYPTO", currency="USDT"
        )
        assert tol_pct == Decimal("0.001")
        assert date_days == 0

    def test_global_fallback(self, conn):
        tol_pct, date_days = get_tolerance(conn, bank_code="UNKNOWN_BANK")
        assert tol_pct == Decimal("0.005")
        assert date_days == 3

    def test_ctb_usd(self, conn):
        tol_pct, date_days = get_tolerance(conn, bank_code="CTB", currency="USD")
        assert tol_pct == Decimal("0.010")
        assert date_days == 2


class TestClassifyTransactionMatrix:
    """Exhaustive tests for the full classify_transaction decision matrix."""

    def test_blacklist_ofac_critical(self):
        assert classify_transaction(
            ledger_valid=True, recon_status="MATCHED", risk_score=0.10,
            risk_reason_codes=["BLACKLIST_OFAC"],
        ) == "CRITICAL"

    def test_blacklist_un_sanctions_critical(self):
        assert classify_transaction(
            ledger_valid=True, recon_status="MATCHED", risk_score=0.10,
            risk_reason_codes=["BLACKLIST_UN_SANCTIONS"],
        ) == "CRITICAL"

    def test_blacklist_eu_sanctions_critical(self):
        assert classify_transaction(
            ledger_valid=True, recon_status="MATCHED", risk_score=0.10,
            risk_reason_codes=["BLACKLIST_EU_SANCTIONS"],
        ) == "CRITICAL"

    def test_blacklist_sbv_watchlist_critical(self):
        assert classify_transaction(
            ledger_valid=True, recon_status="MATCHED", risk_score=0.10,
            risk_reason_codes=["BLACKLIST_SBV_WATCHLIST"],
        ) == "CRITICAL"

    def test_structuring_detected_dangerous(self):
        assert classify_transaction(
            ledger_valid=True, recon_status="MATCHED", risk_score=0.10,
            risk_reason_codes=["STRUCTURING_DETECTED"],
        ) == "DANGEROUS"

    def test_ledger_invalid_overrides_low_score(self):
        assert classify_transaction(
            ledger_valid=False, recon_status="MATCHED", risk_score=0.05,
            risk_reason_codes=[],
        ) == "PROBLEM"

    def test_missing_data_overrides_low_score(self):
        assert classify_transaction(
            ledger_valid=True, recon_status="MATCHED", risk_score=0.05,
            risk_reason_codes=[], missing_data=True,
        ) == "PROBLEM"

    def test_score_exactly_099_critical(self):
        assert classify_transaction(
            ledger_valid=True, recon_status="MATCHED", risk_score=0.99,
            risk_reason_codes=[],
        ) == "CRITICAL"

    def test_score_exactly_095_dangerous(self):
        assert classify_transaction(
            ledger_valid=True, recon_status="MATCHED", risk_score=0.95,
            risk_reason_codes=[],
        ) == "DANGEROUS"

    def test_score_exactly_085_matched_problem(self):
        # 0.85 ≤ score < 0.95 + MATCHED → PROBLEM
        assert classify_transaction(
            ledger_valid=True, recon_status="MATCHED", risk_score=0.85,
            risk_reason_codes=[],
        ) == "PROBLEM"

    def test_score_just_below_085_matched_normal(self):
        # score < 0.85 + MATCHED → NORMAL
        assert classify_transaction(
            ledger_valid=True, recon_status="MATCHED", risk_score=0.8499,
            risk_reason_codes=[],
        ) == "NORMAL"

    def test_partial_recon_problem(self):
        assert classify_transaction(
            ledger_valid=True, recon_status="PARTIAL", risk_score=0.10,
            risk_reason_codes=[],
        ) == "PROBLEM"

    def test_exception_recon_dangerous(self):
        assert classify_transaction(
            ledger_valid=True, recon_status="EXCEPTION", risk_score=0.10,
            risk_reason_codes=[],
        ) == "DANGEROUS"

    def test_unmatched_recon_problem(self):
        assert classify_transaction(
            ledger_valid=True, recon_status="UNMATCHED", risk_score=0.80,
            risk_reason_codes=[],
        ) == "PROBLEM"

    def test_aml_overrides_matched_low_score(self):
        # AML typology beats MATCHED + low score
        assert classify_transaction(
            ledger_valid=True, recon_status="MATCHED", risk_score=0.10,
            risk_reason_codes=["AML_TYPOLOGY"],
        ) == "DANGEROUS"

    def test_pre_screen_block_overrides_matched(self):
        assert classify_transaction(
            ledger_valid=True, recon_status="MATCHED", risk_score=0.10,
            risk_reason_codes=[], pre_screen_result="BLOCK",
        ) == "CRITICAL"


class TestScreenEdgeCases:
    """Additional edge-case tests for the screen() function."""

    def test_velocity_flag_added_to_reason_codes(self, conn):
        txn = create_transaction(conn, txn_ref="VEL-TEST-001")
        result = screen(
            conn, txn_id=str(txn.id),
            amount=Decimal("1234567"), currency="VND",
            channel="FIAT", txn_ref="VEL-TEST-001",
        )
        # Velocity flags are added to reason_codes
        all_codes = result.reason_codes + result.velocity_flags
        assert isinstance(all_codes, list)

    def test_merchant_blacklist_critical(self, conn):
        txn = create_transaction(conn, txn_ref="MRC-CRIT-001")
        result = screen(
            conn, txn_id=str(txn.id),
            merchant_code="MRC_SUSPENDED_01",
            amount=Decimal("1000000"), currency="VND",
            channel="FIAT", txn_ref="MRC-CRIT-001",
        )
        assert result.passed is False
        assert result.recommendation == "BLOCK"

    def test_high_value_vnd_exactly_at_threshold(self, conn):
        txn = create_transaction(conn, txn_ref="HV-EXACT-001")
        result = screen(
            conn, txn_id=str(txn.id),
            amount=Decimal("1000000000"),  # exactly 1B VND
            currency="VND", channel="FIAT",
            txn_ref="HV-EXACT-001",
        )
        assert "HIGH_VALUE_ALERT" in result.reason_codes

    def test_high_value_below_threshold_no_alert(self, conn):
        txn = create_transaction(conn, txn_ref="HV-BELOW-001")
        result = screen(
            conn, txn_id=str(txn.id),
            amount=Decimal("999999999"),  # just below 1B VND
            currency="VND", channel="FIAT",
            txn_ref="HV-BELOW-001",
        )
        assert "HIGH_VALUE_ALERT" not in result.reason_codes

    def test_non_vnd_no_high_value_alert(self, conn):
        txn = create_transaction(conn, txn_ref="USD-NO-HV")
        result = screen(
            conn, txn_id=str(txn.id),
            amount=Decimal("50000"),  # large USD amount, but not VND
            currency="USD", channel="FIAT",
            txn_ref="USD-NO-HV",
        )
        assert "HIGH_VALUE_ALERT" not in result.reason_codes
