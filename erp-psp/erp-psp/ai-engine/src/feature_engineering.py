from __future__ import annotations

import json
import math
from pathlib import Path

import polars as pl


IBM_COLUMN_MAP = {
    "Timestamp": "timestamp",
    "From Bank": "from_bank",
    "Account": "account",
    "To Bank": "to_bank",
    "Account.1": "account_1",
    "Amount Received": "amount_received",
    "Receiving Currency": "receiving_currency",
    "Amount Paid": "amount_paid",
    "Payment Currency": "payment_currency",
    "Payment Format": "payment_format",
    "Is Laundering": "is_laundering",
    "Is_Laundering": "is_laundering",
}

DEFAULT_USD_RATES = {
    "USD": 1.0,
    "VND": 1.0 / 25_000.0,
    "EUR": 1.08,
    "GBP": 1.27,
    "JPY": 0.0067,
    "SGD": 0.74,
    "HKD": 0.128,
    "AUD": 0.66,
    "CAD": 0.74,
    "CNY": 0.14,
    "USDT": 1.0,
}


class FeatureEngineer:
    def __init__(self) -> None:
        self.account_stats: dict[str, dict[str, float]] = {}
        self.payment_format_mapping: dict[str, int] = {}
        self.usd_rates: dict[str, float] = dict(DEFAULT_USD_RATES)

    def fit(self, df: pl.DataFrame) -> "FeatureEngineer":
        frame = self._standardize_columns(df)
        if frame.is_empty():
            self.account_stats = {}
            self.payment_format_mapping = {}
            return self

        stats = (
            frame.group_by("account")
            .agg(
                pl.col("amount_paid").mean().alias("mean"),
                pl.col("amount_paid").std(ddof=0).alias("std"),
            )
            .with_columns(
                pl.when(pl.col("std").is_null() | (pl.col("std") <= 0))
                .then(pl.lit(1.0))
                .otherwise(pl.col("std"))
                .alias("std")
            )
        )
        self.account_stats = {
            str(row[0]): {"mean": float(row[1]), "std": float(row[2])}
            for row in stats.select("account", "mean", "std").iter_rows()
        }

        payment_formats = (
            frame.select(pl.col("payment_format").cast(pl.Utf8))
            .drop_nulls()
            .unique()
            .sort("payment_format")
            .get_column("payment_format")
            .to_list()
        )
        self.payment_format_mapping = {
            str(value): index for index, value in enumerate(payment_formats)
        }
        return self

    def transform(self, df: pl.DataFrame) -> pl.DataFrame:
        if not self.account_stats and not self.payment_format_mapping:
            raise ValueError("FeatureEngineer must be fit before transform")

        frame = self._standardize_columns(df)
        if frame.is_empty():
            return frame

        frame = frame.sort("timestamp").with_row_index(name="_row_id")
        frame = frame.with_columns(
            [
                self._amount_log_expr(),
                self._amount_usd_equiv_expr(),
                self._currency_mismatch_expr(),
                self._fx_rate_implied_expr(),
                self._round_number_expr(),
                self._payment_format_encoding_expr(),
                self._amount_bucket_expr(),
            ]
        )

        frame = frame.with_columns(
            [
                pl.col("amount_paid")
                .is_not_null()
                .cast(pl.Int64)
                .rolling_sum_by("timestamp", window_size="1h")
                .over("account")
                .fill_null(0)
                .alias("txn_count_1h"),
                pl.col("amount_paid")
                .is_not_null()
                .cast(pl.Int64)
                .rolling_sum_by("timestamp", window_size="24h")
                .over("account")
                .fill_null(0)
                .alias("txn_count_24h"),
                pl.col("amount_paid")
                .rolling_sum_by("timestamp", window_size="24h")
                .over("account")
                .fill_null(0)
                .alias("amount_sum_24h"),
                pl.col("amount_paid")
                .rank("average")
                .over("account")
                .cast(pl.Float64)
                .truediv(pl.len().over("account").cast(pl.Float64))
                .alias("percentile_rank"),
            ]
        )

        unique_window_features = self._build_unique_window_features(frame)
        frame = frame.join(unique_window_features, on="_row_id", how="left")

        frame = frame.with_columns(
            [
                pl.when(pl.col("txn_count_24h") > 0)
                .then((pl.col("unique_recipients_24h") / pl.col("txn_count_24h")).clip(0, 1))
                .otherwise(0)
                .alias("fan_out_ratio"),
                (pl.col("unique_banks_24h") > 5).cast(pl.Int8).alias("fan_in_flag"),
            ]
        )

        circular_flags = self._build_circular_flags(frame)
        frame = frame.join(circular_flags, on="_row_id", how="left")

        account_stats_df = pl.DataFrame(
            [
                {
                    "account": account,
                    "account_mean": values["mean"],
                    "account_std": values["std"],
                }
                for account, values in self.account_stats.items()
            ]
        )
        if not account_stats_df.is_empty():
            frame = frame.join(account_stats_df, on="account", how="left")
        else:
            frame = frame.with_columns(
                [
                    pl.lit(0.0).alias("account_mean"),
                    pl.lit(1.0).alias("account_std"),
                ]
            )

        frame = frame.with_columns(
            [
                pl.when(pl.col("account_std").is_null() | (pl.col("account_std") <= 0))
                .then(1.0)
                .otherwise(pl.col("account_std"))
                .alias("account_std"),
                ((pl.col("amount_paid") - pl.col("account_mean")) / pl.col("account_std"))
                .fill_null(0.0)
                .alias("z_score_amount"),
            ]
        )

        pair_frequency = (
            frame.group_by(["from_bank", "to_bank"])
            .len()
            .rename({"len": "pair_frequency"})
        )
        frame = frame.join(pair_frequency, on=["from_bank", "to_bank"], how="left")
        frame = frame.with_columns(
            [
                pl.col("pair_frequency").fill_null(0).cast(pl.Int64).alias("pair_frequency"),
                (pl.col("pair_frequency") > 5).cast(pl.Int8).alias("is_known_pair"),
                pl.col("unique_recipients_24h").fill_null(0).cast(pl.Int64).alias(
                    "unique_recipients_24h"
                ),
                pl.col("unique_banks_24h").fill_null(0).cast(pl.Int64).alias("unique_banks_24h"),
                pl.col("circular_flag").fill_null(0).cast(pl.Int8).alias("circular_flag"),
            ]
        )

        frame = frame.drop(["_row_id", "account_mean", "account_std"])
        return frame

    def fit_transform(self, df: pl.DataFrame) -> pl.DataFrame:
        return self.fit(df).transform(df)

    def save_config(self, path: str) -> None:
        payload = {
            "account_stats": self.account_stats,
            "payment_format_mapping": self.payment_format_mapping,
            "usd_rates": self.usd_rates,
        }
        file_path = Path(path)
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")

    @classmethod
    def load_config(cls, path: str) -> "FeatureEngineer":
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        instance = cls()
        instance.account_stats = {
            str(account): {"mean": float(values["mean"]), "std": float(values["std"])}
            for account, values in payload.get("account_stats", {}).items()
        }
        instance.payment_format_mapping = {
            str(key): int(value)
            for key, value in payload.get("payment_format_mapping", {}).items()
        }
        instance.usd_rates = {
            str(key): float(value) for key, value in payload.get("usd_rates", {}).items()
        }
        return instance

    def _standardize_columns(self, df: pl.DataFrame) -> pl.DataFrame:
        rename_map = {
            source: target for source, target in IBM_COLUMN_MAP.items() if source in df.columns
        }
        frame = df.rename(rename_map)
        if "timestamp" in frame.columns:
            frame = frame.with_columns(pl.col("timestamp").cast(pl.Datetime, strict=False))
        if "amount_paid" in frame.columns:
            frame = frame.with_columns(pl.col("amount_paid").cast(pl.Float64, strict=False))
        if "amount_received" in frame.columns:
            frame = frame.with_columns(pl.col("amount_received").cast(pl.Float64, strict=False))
        if "is_laundering" in frame.columns:
            frame = frame.with_columns(pl.col("is_laundering").cast(pl.Int8, strict=False))
        return frame

    def _amount_log_expr(self) -> pl.Expr:
        return pl.when(pl.col("amount_paid") > 0).then(pl.col("amount_paid").log1p()).otherwise(0.0).alias(
            "amount_log"
        )

    def _amount_usd_equiv_expr(self) -> pl.Expr:
        return (
            pl.col("amount_paid")
            * pl.col("payment_currency")
            .cast(pl.Utf8)
            .replace(self.usd_rates)
            .fill_null(1.0)
            .cast(pl.Float64)
        ).alias("amount_usd_equiv")

    def _currency_mismatch_expr(self) -> pl.Expr:
        return (pl.col("payment_currency") != pl.col("receiving_currency")).cast(pl.Int8).alias(
            "currency_mismatch"
        )

    def _fx_rate_implied_expr(self) -> pl.Expr:
        return (
            pl.when((pl.col("payment_currency") != pl.col("receiving_currency")) & (pl.col("amount_paid") > 0))
            .then(pl.col("amount_received") / pl.col("amount_paid"))
            .otherwise(1.0)
            .alias("fx_rate_implied")
        )

    def _round_number_expr(self) -> pl.Expr:
        return ((pl.col("amount_paid") % 1000 == 0).fill_null(False).cast(pl.Int8)).alias(
            "is_round_number"
        )

    def _payment_format_encoding_expr(self) -> pl.Expr:
        if not self.payment_format_mapping:
            return pl.lit(-1).alias("payment_format_enc")
        return (
            pl.col("payment_format")
            .cast(pl.Utf8)
            .replace(self.payment_format_mapping)
            .fill_null(-1)
            .cast(pl.Int64)
            .alias("payment_format_enc")
        )

    def _amount_bucket_expr(self) -> pl.Expr:
        return (
            pl.when(pl.col("amount_paid") <= 0)
            .then(pl.lit("0"))
            .when(pl.col("amount_paid") <= 500_000)
            .then(pl.lit("0-500000"))
            .when(pl.col("amount_paid") <= 2_000_000)
            .then(pl.lit("500000-2000000"))
            .when(pl.col("amount_paid") <= 10_000_000)
            .then(pl.lit("2000000-10000000"))
            .otherwise(pl.lit("10000000+"))
            .alias("amount_bucket")
        )

    def _build_unique_window_features(self, frame: pl.DataFrame) -> pl.DataFrame:
        base = frame.select(["_row_id", "account", "timestamp", "account_1", "to_bank"])
        joined = base.join(base, on="account", suffix="_match", how="inner").filter(
            (pl.col("timestamp_match") <= pl.col("timestamp"))
            & (pl.col("timestamp_match") > (pl.col("timestamp") - pl.duration(hours=24)))
        )
        return (
            joined.group_by("_row_id")
            .agg(
                pl.col("account_1_match").n_unique().alias("unique_recipients_24h"),
                pl.col("to_bank_match").n_unique().alias("unique_banks_24h"),
            )
            .with_columns(
                [
                    pl.col("unique_recipients_24h").fill_null(0).cast(pl.Int64),
                    pl.col("unique_banks_24h").fill_null(0).cast(pl.Int64),
                ]
            )
        )

    def _build_circular_flags(self, frame: pl.DataFrame) -> pl.DataFrame:
        base = frame.select(["_row_id", "timestamp", "account", "account_1"]).sort("_row_id")
        step_1 = base.select(
            [
                pl.col("_row_id").alias("_row_id_1"),
                pl.col("timestamp").alias("timestamp_1"),
                pl.col("account").alias("account_1_src"),
                pl.col("account_1").alias("account_1_dst"),
            ]
        ).with_columns((pl.col("_row_id_1") - 1).alias("join_id_1"))
        step_2 = base.select(
            [
                pl.col("_row_id").alias("_row_id_2"),
                pl.col("timestamp").alias("timestamp_2"),
                pl.col("account").alias("account_2_src"),
                pl.col("account_1").alias("account_2_dst"),
            ]
        ).with_columns((pl.col("_row_id_2") - 2).alias("join_id_2"))

        return (
            base.join(step_1, left_on="_row_id", right_on="join_id_1", how="left")
            .join(step_2, left_on="_row_id", right_on="join_id_2", how="left")
            .with_columns(
                (
                    (pl.col("account") == pl.col("account_2_dst"))
                    & (pl.col("account_1") == pl.col("account_1_src"))
                    & ((pl.col("timestamp_2") - pl.col("timestamp")).abs() <= pl.duration(hours=48))
                )
                .fill_null(False)
                .cast(pl.Int8)
                .alias("circular_flag")
            )
            .select(["_row_id", "circular_flag"])
        )


def build_transaction_features(payload: dict) -> dict[str, float]:
    amount = float(payload.get("amount", 0) or 0)
    channel = str(payload.get("channel", "unknown")).lower()
    high_risk_channel = 1.0 if channel in {"crypto", "cross_border"} else 0.0
    return {
        "amount": amount,
        "amount_log": 0.0 if amount <= 0 else math.log1p(amount),
        "high_risk_channel": high_risk_channel,
    }
