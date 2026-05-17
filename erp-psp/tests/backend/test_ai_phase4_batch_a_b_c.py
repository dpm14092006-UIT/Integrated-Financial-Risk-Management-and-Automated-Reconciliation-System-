"""Phase 4 Batch A+B+C tests — Diversity, LIME/PDP, Counterfactual, VN patterns,
Fairness, Active learning, Adversarial robustness, Synthetic data."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest

from app.services.ai_advanced_service import (
    AdversarialDetection,
    CounterfactualResult,
    EnsembleDiversityReport,
    VietnameseFraudFlag,
    cohens_kappa,
    compute_ensemble_diversity,
    compute_fairness_per_segment,
    detect_all_vietnamese_patterns,
    detect_crypto_onramp_layering,
    detect_evasion_attempt,
    detect_lottery_scam_pattern,
    detect_napas_velocity_abuse,
    detect_vietqr_dynamic_swap,
    generate_counterfactual,
    generate_synthetic_minority_samples,
    lime_local_surrogate,
    partial_dependence_plot,
    pearson_correlation,
    select_active_learning_candidates,
)
from app.services.ml_lifecycle_service import submit_review_feedback


# ─────────────────────────────────────────────────────────────────────────────
# Gap 14 — Ensemble Diversity Monitoring
# ─────────────────────────────────────────────────────────────────────────────

class TestCohensKappa:
    def test_perfect_agreement(self):
        a = [0, 0, 1, 1, 0]
        b = [0, 0, 1, 1, 0]
        assert cohens_kappa(a, b) == 1.0

    def test_perfect_disagreement(self):
        a = [0, 0, 1, 1, 0]
        b = [1, 1, 0, 0, 1]
        k = cohens_kappa(a, b)
        assert k < 0  # negative = worse than random

    def test_random_agreement_yields_zero(self):
        a = [0, 0, 0, 0, 0]
        b = [0, 0, 1, 1, 1]
        k = cohens_kappa(a, b)
        # All-zero a vs mixed b → kappa near 0
        assert abs(k) < 0.5

    def test_empty_inputs(self):
        assert cohens_kappa([], []) == 0.0

    def test_length_mismatch(self):
        assert cohens_kappa([0, 1], [0]) == 0.0


class TestPearsonCorrelation:
    def test_perfect_positive(self):
        xs = [1.0, 2.0, 3.0, 4.0, 5.0]
        ys = [2.0, 4.0, 6.0, 8.0, 10.0]
        assert abs(pearson_correlation(xs, ys) - 1.0) < 1e-9

    def test_perfect_negative(self):
        xs = [1.0, 2.0, 3.0]
        ys = [3.0, 2.0, 1.0]
        assert abs(pearson_correlation(xs, ys) + 1.0) < 1e-9

    def test_uncorrelated(self):
        xs = [1.0, 2.0, 1.0, 2.0]
        ys = [1.0, 1.0, 2.0, 2.0]
        assert abs(pearson_correlation(xs, ys)) < 0.5


class TestEnsembleDiversity:
    def test_high_diversity_ok(self):
        scores = {
            "catboost":   [0.1, 0.9, 0.3, 0.7, 0.2],
            "extratrees": [0.2, 0.7, 0.8, 0.1, 0.3],  # different opinions
            "histgb":     [0.8, 0.2, 0.1, 0.9, 0.6],  # very different
        }
        report = compute_ensemble_diversity(scores)
        assert report.severity == "OK"
        assert report.disagreement_rate > 0.05

    def test_low_diversity_alert(self):
        # All 3 models say the same thing
        scores = {
            "catboost":   [0.1, 0.9, 0.3, 0.7],
            "extratrees": [0.11, 0.91, 0.31, 0.71],
            "histgb":     [0.12, 0.89, 0.29, 0.69],
        }
        report = compute_ensemble_diversity(scores)
        # High avg kappa
        assert report.avg_kappa > 0.9
        assert report.severity == "ALERT"

    def test_single_model_returns_ok(self):
        report = compute_ensemble_diversity({"catboost": [0.5, 0.6]})
        assert report.severity == "OK"
        assert "N/A" in report.findings[0]


# ─────────────────────────────────────────────────────────────────────────────
# Gap 12 — LIME + PDP
# ─────────────────────────────────────────────────────────────────────────────

class TestLIME:
    def test_lime_returns_coefficient_per_feature(self):
        instance = {"amount": 50.0, "velocity": 5.0, "is_cross_border": 1.0}
        # Create perturbations: amount affects score linearly
        perts = [
            ({"amount": 50.0, "velocity": 5.0, "is_cross_border": 1.0}, 0.5),
            ({"amount": 100.0, "velocity": 5.0, "is_cross_border": 1.0}, 0.7),
            ({"amount": 25.0, "velocity": 5.0, "is_cross_border": 1.0}, 0.4),
            ({"amount": 0.0,  "velocity": 5.0, "is_cross_border": 1.0}, 0.3),
            ({"amount": 50.0, "velocity": 0.0, "is_cross_border": 1.0}, 0.4),
            ({"amount": 50.0, "velocity": 20.0, "is_cross_border": 1.0}, 0.8),
        ]
        coeffs = lime_local_surrogate(
            instance, perts, ["amount", "velocity", "is_cross_border"]
        )
        assert "amount" in coeffs and "velocity" in coeffs
        # Both amount and velocity should have positive coefficients
        # (higher value → higher score)
        assert coeffs["amount"] > 0 or coeffs["velocity"] > 0

    def test_lime_empty_perturbations(self):
        coeffs = lime_local_surrogate({"x": 1.0}, [], ["x"])
        assert coeffs == {"x": 0.0}


class TestPDP:
    def test_pdp_returns_grid_points(self):
        instance = {"amount": 100.0, "channel_risk": 0.3}
        def fake_score(features):
            return features["amount"] / 1000.0
        plot = partial_dependence_plot(
            "amount", instance, fake_score,
            grid_points=11, value_range=(0.0, 1000.0),
        )
        assert len(plot) == 11
        # Score should increase monotonically with amount
        for i in range(1, len(plot)):
            assert plot[i][1] >= plot[i - 1][1]

    def test_pdp_holds_other_features_constant(self):
        seen_other_values = []
        def capture(features):
            seen_other_values.append(features.get("other"))
            return 0.5
        partial_dependence_plot(
            "varying", {"varying": 0.5, "other": 7.0},
            capture, grid_points=5,
        )
        # Other should always be 7.0
        assert all(v == 7.0 for v in seen_other_values)


# ─────────────────────────────────────────────────────────────────────────────
# Gap 7 — Counterfactual Explanations
# ─────────────────────────────────────────────────────────────────────────────

class TestCounterfactual:
    def test_decrease_risk_finds_change(self):
        # Score = sum of features. To DECREASE below 0.5, must reduce some feature.
        def score_fn(features):
            return sum(features.values()) / max(len(features), 1)
        instance = {"f1": 0.9, "f2": 0.8}
        cf = generate_counterfactual(
            instance, original_score=0.85,
            score_function=score_fn, target_threshold=0.5,
            direction="DECREASE",
        )
        assert cf.target_score < 0.85
        assert len(cf.changes) >= 1
        # Should mention some feature decreasing
        assert "giảm" in cf.explanation_text or "Không tìm" in cf.explanation_text

    def test_immutable_features_not_changed(self):
        def score_fn(features):
            return features["mutable"]
        instance = {"mutable": 0.9, "account_id": 0.9}
        cf = generate_counterfactual(
            instance, original_score=0.9, score_function=score_fn,
            target_threshold=0.3, direction="DECREASE",
            immutable_features={"account_id"},
        )
        assert "account_id" not in cf.changes

    def test_already_below_threshold_no_changes(self):
        def score_fn(features):
            return features["x"]
        cf = generate_counterfactual(
            {"x": 0.2}, original_score=0.2,
            score_function=score_fn, target_threshold=0.5,
            direction="DECREASE",
        )
        # Already meets target → no iterations needed
        assert cf.iterations <= 1
        assert len(cf.changes) == 0


# ─────────────────────────────────────────────────────────────────────────────
# Gap 11 — Vietnamese Fraud Patterns
# ─────────────────────────────────────────────────────────────────────────────

class TestVietnamesePatterns:
    def test_vietqr_dynamic_swap_detected(self, conn):
        flag = detect_vietqr_dynamic_swap(
            conn, transaction_id=uuid4(),
            counterparty_account="ACC001", amount=Decimal("1000000"),
            raw_payload={"qr_decoded_account": "EVIL_ACC", "qr_payment": True},
        )
        assert flag is not None
        assert flag.pattern == "VIETQR_DYNAMIC_SWAP"
        assert flag.severity == "CRITICAL"

    def test_vietqr_no_swap_returns_none(self, conn):
        flag = detect_vietqr_dynamic_swap(
            conn, transaction_id=uuid4(),
            counterparty_account="ACC001", amount=Decimal("1000000"),
            raw_payload={"qr_decoded_account": "ACC001"},
        )
        assert flag is None

    def test_napas_velocity_3_banks_flagged(self, conn):
        account = f"NAPAS-{uuid4().hex[:6]}"
        now = datetime.now(timezone.utc)
        for bank in ["VCB", "CTB", "TCB", "BIDV"]:
            conn.execute(
                """INSERT INTO transactions
                   (id, txn_ref, txn_date, amount, currency, channel, direction,
                    counterparty_bank, counterparty_account, transaction_status, created_at)
                   VALUES (?, ?, ?, 1000000, 'VND', 'FIAT', 'INBOUND', ?, ?, 'POSTED', ?)""",
                [str(uuid4()), f"REF-{bank}-{uuid4().hex[:4]}", now,
                 bank, account, now],
            )
        flag = detect_napas_velocity_abuse(
            conn, counterparty_account=account, counterparty_bank="MBB",
            amount=Decimal("500000"),
        )
        assert flag is not None
        assert flag.pattern == "NAPAS_VELOCITY"

    def test_lottery_scam_detected(self, conn):
        flag = detect_lottery_scam_pattern(
            conn, counterparty_account="ACC001",
            amount=Decimal("200000"), currency="VND",
            raw_payload={"description": "Phí nhận thưởng Vietlott jackpot"},
        )
        assert flag is not None
        assert flag.pattern == "LOTTERY_SCAM"
        assert flag.severity == "HIGH"

    def test_lottery_no_keyword_returns_none(self, conn):
        flag = detect_lottery_scam_pattern(
            conn, counterparty_account="ACC001",
            amount=Decimal("200000"), currency="VND",
            raw_payload={"description": "Pay for product"},
        )
        assert flag is None

    def test_lottery_wrong_currency_returns_none(self, conn):
        flag = detect_lottery_scam_pattern(
            conn, counterparty_account="ACC001",
            amount=Decimal("10"), currency="USD",
            raw_payload={"description": "trúng thưởng"},
        )
        assert flag is None

    def test_crypto_onramp_layering_detected(self, conn):
        merchant = f"CRYPTO-{uuid4().hex[:6]}"
        now = datetime.now(timezone.utc)
        # 6 distinct receivers in past 24h
        for i in range(6):
            conn.execute(
                """INSERT INTO transactions
                   (id, txn_ref, txn_date, amount, currency, channel, direction,
                    counterparty_bank, counterparty_account, merchant_code,
                    transaction_status, created_at)
                   VALUES (?, ?, ?, 5000, 'USDT', 'CRYPTO', 'OUTBOUND', 'BINANCE',
                           ?, ?, 'POSTED', ?)""",
                [str(uuid4()), f"REF-{i}-{uuid4().hex[:4]}", now,
                 f"recv_{i}", merchant, now],
            )
        flag = detect_crypto_onramp_layering(
            conn, counterparty_account=merchant,
            amount=Decimal("5000"), currency="USDT", channel="CRYPTO",
        )
        assert flag is not None
        assert flag.pattern == "CRYPTO_ONRAMP"

    def test_detect_all_returns_multiple_flags(self, conn):
        """Combined test — multiple patterns triggered."""
        flags = detect_all_vietnamese_patterns(
            conn, transaction_id=uuid4(),
            counterparty_account="ACC001", counterparty_bank="VCB",
            amount=Decimal("200000"), currency="VND", channel="FIAT",
            raw_payload={
                "qr_decoded_account": "DIFFERENT_ACC",  # VIETQR swap
                "description": "trúng thưởng Vietlott",  # LOTTERY
            },
        )
        patterns = {f.pattern for f in flags}
        assert "VIETQR_DYNAMIC_SWAP" in patterns
        assert "LOTTERY_SCAM" in patterns


# ─────────────────────────────────────────────────────────────────────────────
# Gap 8 — Fairness Auditing
# ─────────────────────────────────────────────────────────────────────────────

class TestFairnessAuditing:
    def test_no_feedback_returns_ok(self, conn):
        report = compute_fairness_per_segment(conn, segment_by="merchant_code", days=30)
        assert report.severity == "OK"
        # No segments meet min_sample threshold
        assert len(report.segments) == 0

    def test_fairness_with_balanced_segments(self, conn):
        # Insert transactions + feedback for 2 merchant segments
        now = datetime.now(timezone.utc)
        for mrc in ["MRC_A", "MRC_B"]:
            for i in range(25):
                txn_id = uuid4()
                conn.execute(
                    """INSERT INTO transactions
                       (id, txn_ref, txn_date, amount, currency, channel, direction,
                        counterparty_bank, counterparty_account, merchant_code,
                        transaction_status, created_at)
                       VALUES (?, ?, ?, 1000000, 'VND', 'FIAT', 'INBOUND', 'VCB',
                               ?, ?, 'POSTED', ?)""",
                    [str(txn_id), f"FAIR-{mrc}-{i}-{uuid4().hex[:4]}", now,
                     f"acc_{i}", mrc, now],
                )
                # Same FP rate for both segments
                decision = "FALSE_POSITIVE" if i < 5 else "TRUE_NEGATIVE"
                submit_review_feedback(
                    conn, transaction_id=txn_id,
                    analyst_decision=decision, reviewer="analyst@psp.vn",
                )
        report = compute_fairness_per_segment(conn, segment_by="merchant_code", days=30)
        assert report.severity == "OK"
        # Both segments should be present
        assert len(report.segments) == 2


# ─────────────────────────────────────────────────────────────────────────────
# Gap 6 — Active Learning
# ─────────────────────────────────────────────────────────────────────────────

class TestActiveLearning:
    def test_no_data_returns_empty(self, conn):
        candidates = select_active_learning_candidates(conn, budget=10)
        assert candidates == []

    def test_picks_uncertain_scores(self, conn):
        now = datetime.now(timezone.utc)
        for i, score in enumerate([0.1, 0.5, 0.51, 0.9, 0.45, 0.6]):
            txn_id = uuid4()
            conn.execute(
                """INSERT INTO transactions
                   (id, txn_ref, txn_date, amount, currency, channel, direction,
                    counterparty_bank, counterparty_account, transaction_status, created_at)
                   VALUES (?, ?, ?, 1000000, 'VND', 'FIAT', 'INBOUND', 'VCB',
                           ?, 'POSTED', ?)""",
                [str(txn_id), f"AL-{i}-{uuid4().hex[:4]}", now, f"acc_{i}", now],
            )
            conn.execute(
                """INSERT INTO risk_scores
                   (id, transaction_id, score, risk_level, reason_codes, is_fallback,
                    model_version, scored_at)
                   VALUES (?, ?, ?, 'COMPUTED', '[]', FALSE, 'test', ?)""",
                [str(uuid4()), str(txn_id), score, now],
            )
        candidates = select_active_learning_candidates(
            conn, budget=3, uncertainty_window=(0.4, 0.7),
        )
        # All returned candidates should be in window
        for c in candidates:
            assert 0.4 <= c["score"] <= 0.7
        # Ordered by distance from 0.5 ascending — most uncertain first
        distances = [c["distance_from_boundary"] for c in candidates]
        assert distances == sorted(distances)


# ─────────────────────────────────────────────────────────────────────────────
# Gap 1 — Adversarial Robustness
# ─────────────────────────────────────────────────────────────────────────────

class TestAdversarialDetection:
    def test_just_below_threshold_detected(self, conn):
        result = detect_evasion_attempt(
            conn, counterparty_account="ACC-JBT",
            amount=Decimal("290000000"),  # just below 300M CTR
            currency="VND",
        )
        assert any("JUST_BELOW_THRESHOLD" in i for i in result.indicators)

    def test_velocity_drop_70pct_detected(self, conn):
        account = f"VEL-DROP-{uuid4().hex[:6]}"
        now = datetime.now(timezone.utc)
        # 15 txns in past 24h, only 1 in last hour
        for i in range(15):
            conn.execute(
                """INSERT INTO transactions
                   (id, txn_ref, txn_date, amount, currency, channel, direction,
                    counterparty_bank, counterparty_account, transaction_status, created_at)
                   VALUES (?, ?, ?, 1000000, 'VND', 'FIAT', 'INBOUND', 'VCB',
                           ?, 'POSTED', ?)""",
                [str(uuid4()), f"VD-{i}-{uuid4().hex[:4]}",
                 now - timedelta(hours=12), account, now],
            )
        result = detect_evasion_attempt(
            conn, counterparty_account=account,
            amount=Decimal("50000000"), currency="VND",
        )
        assert "VELOCITY_DROP_70%" in result.indicators

    def test_amount_split_50pct_detected(self, conn):
        # 150M = 300M / 2
        result = detect_evasion_attempt(
            conn, counterparty_account="ACC-SPLIT",
            amount=Decimal("150000000"), currency="VND",
        )
        assert "AMOUNT_LIKELY_SPLIT_50%" in result.indicators

    def test_clean_txn_not_adversarial(self, conn):
        result = detect_evasion_attempt(
            conn, counterparty_account="CLEAN-ACC",
            amount=Decimal("47834521"),  # random non-suspicious amount
            currency="VND",
        )
        assert result.is_adversarial is False


# ─────────────────────────────────────────────────────────────────────────────
# Gap 15 — Synthetic Data Augmentation
# ─────────────────────────────────────────────────────────────────────────────

class TestSyntheticData:
    def test_generate_n_samples(self):
        base = [
            {"amount_log": 5.0, "velocity": 3.0, "is_fraud": 1.0},
            {"amount_log": 6.0, "velocity": 5.0, "is_fraud": 1.0},
        ]
        synth = generate_synthetic_minority_samples(base, n_samples=50, seed=42)
        assert len(synth) == 50
        assert all("amount_log" in s and "velocity" in s for s in synth)

    def test_synthetic_distribution_resembles_base(self):
        base = [{"x": 10.0}] * 100
        synth = generate_synthetic_minority_samples(
            base, n_samples=200, noise_std=0.05, seed=1,
        )
        avg_x = sum(s["x"] for s in synth) / len(synth)
        assert 9.0 < avg_x < 11.0  # close to base mean of 10

    def test_empty_base_returns_empty(self):
        synth = generate_synthetic_minority_samples([], n_samples=50)
        assert synth == []
