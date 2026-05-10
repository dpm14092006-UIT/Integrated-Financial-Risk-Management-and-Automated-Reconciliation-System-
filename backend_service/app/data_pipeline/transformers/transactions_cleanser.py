import re
from typing import Dict, List, Optional

import polars as pl


class TransactionsCleanser:
    default_required_columns = [
        "sender_account",
        "receiver_account",
        "amount",
        "currency",
    ]

    def clean(
        self,
        df: pl.DataFrame,
        required_columns: Optional[List[str]] = None,
        column_overrides: Optional[Dict[str, str]] = None,
    ) -> pl.DataFrame:
        df = self._standardize_columns(df)
        df = self._apply_overrides(df, column_overrides)
        df = self._apply_synonyms(df)

        required = required_columns or self.default_required_columns
        missing = [col for col in required if col not in df.columns]
        if missing:
            raise ValueError(f"Missing required columns: {', '.join(missing)}")

        df = df.with_columns(self._cast_columns(df))
        df = df.drop_nulls(required)

        dedup_keys = self._dedup_keys(df)
        if dedup_keys:
            df = df.unique(subset=dedup_keys)

        return df

    def _standardize_columns(self, df: pl.DataFrame) -> pl.DataFrame:
        rename_map = {col: self._normalize_column(col) for col in df.columns}
        return df.rename(rename_map)

    def _normalize_column(self, name: str) -> str:
        normalized = name.strip().lower()
        normalized = normalized.replace(" ", "_").replace("-", "_").replace("/", "_")
        normalized = normalized.replace(".", "_")
        normalized = re.sub(r"__+", "_", normalized)
        return normalized

    def _apply_overrides(
        self, df: pl.DataFrame, column_overrides: Optional[Dict[str, str]]
    ) -> pl.DataFrame:
        if not column_overrides:
            return df

        rename_map = {}
        for canonical, source in column_overrides.items():
            canonical_norm = self._normalize_column(canonical)
            source_norm = self._normalize_column(source)
            if source_norm in df.columns:
                rename_map[source_norm] = canonical_norm
        if rename_map:
            return df.rename(rename_map)
        return df

    def _apply_synonyms(self, df: pl.DataFrame) -> pl.DataFrame:
        synonyms = {
            "event_ts": ["timestamp", "time", "date"],
            "sender_account": ["from_account", "sender", "origin_account", "account"],
            "receiver_account": [
                "to_account",
                "receiver",
                "destination_account",
                "account_1",
                "account_2",
            ],
            "sender_bank": ["from_bank", "origin_bank"],
            "receiver_bank": ["to_bank", "destination_bank"],
            "amount": ["amount_paid", "amount_received", "amt"],
            "currency": ["payment_currency", "receiving_currency"],
            "reference": ["ref", "transaction_ref", "payment_reference"],
            "is_laundering": ["laundering", "is_fraud"],
        }

        rename_map = {}
        for canonical, candidates in synonyms.items():
            if canonical in df.columns:
                continue
            for candidate in candidates:
                if candidate in df.columns:
                    rename_map[candidate] = canonical
                    break

        if rename_map:
            df = df.rename(rename_map)
        return df

    def _cast_columns(self, df: pl.DataFrame) -> List[pl.Expr]:
        exprs: List[pl.Expr] = []

        if "event_ts" in df.columns:
            exprs.append(pl.col("event_ts").cast(pl.Utf8).str.strip_chars())
        if "sender_account" in df.columns:
            exprs.append(pl.col("sender_account").cast(pl.Utf8).str.strip_chars())
        if "receiver_account" in df.columns:
            exprs.append(pl.col("receiver_account").cast(pl.Utf8).str.strip_chars())
        if "currency" in df.columns:
            exprs.append(pl.col("currency").cast(pl.Utf8).str.strip_chars())
        if "reference" in df.columns:
            exprs.append(pl.col("reference").cast(pl.Utf8).str.strip_chars())
        if "sender_bank" in df.columns:
            exprs.append(pl.col("sender_bank").cast(pl.Utf8).str.strip_chars())
        if "receiver_bank" in df.columns:
            exprs.append(pl.col("receiver_bank").cast(pl.Utf8).str.strip_chars())
        if "amount" in df.columns:
            exprs.append(pl.col("amount").cast(pl.Float64, strict=False))
        if "is_laundering" in df.columns:
            raw = pl.col("is_laundering").cast(pl.Utf8).str.to_lowercase()
            exprs.append(
                pl.when(raw.is_in(["1", "true", "yes"]))
                .then(pl.lit(True))
                .when(raw.is_in(["0", "false", "no"]))
                .then(pl.lit(False))
                .otherwise(None)
                .alias("is_laundering")
            )

        return exprs

    def _dedup_keys(self, df: pl.DataFrame) -> List[str]:
        candidates = [
            "event_ts",
            "sender_account",
            "receiver_account",
            "amount",
            "currency",
            "reference",
        ]
        return [col for col in candidates if col in df.columns]
