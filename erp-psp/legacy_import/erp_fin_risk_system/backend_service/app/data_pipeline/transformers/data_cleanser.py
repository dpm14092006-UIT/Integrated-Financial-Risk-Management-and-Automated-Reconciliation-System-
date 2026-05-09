import re
from typing import Iterable, List, Dict, Any

import polars as pl


class OutlierCleanser:
    def cleanse(self, records: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return list(records)


class AccountsCleanser:
    required_columns = [
        "bank_name",
        "bank_id",
        "account_number",
        "entity_id",
        "entity_name",
    ]

    def clean(self, df: pl.DataFrame) -> pl.DataFrame:
        df = self._standardize_columns(df)
        missing = [col for col in self.required_columns if col not in df.columns]
        if missing:
            raise ValueError(f"Missing required columns: {', '.join(missing)}")

        df = df.with_columns(
            [
                pl.col(col).cast(pl.Utf8).str.strip_chars().alias(col)
                for col in self.required_columns
            ]
        )
        df = df.drop_nulls(self.required_columns)
        df = df.unique(subset=["account_number"])
        return df

    def _standardize_columns(self, df: pl.DataFrame) -> pl.DataFrame:
        rename_map = {col: self._normalize_column(col) for col in df.columns}
        return df.rename(rename_map)

    def _normalize_column(self, name: str) -> str:
        normalized = name.strip().lower()
        normalized = normalized.replace(" ", "_").replace("-", "_").replace("/", "_")
        normalized = re.sub(r"__+", "_", normalized)
        return normalized
