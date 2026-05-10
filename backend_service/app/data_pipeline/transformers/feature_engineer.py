from typing import Iterable, List, Dict, Any

import polars as pl


class AI_FeatureBuilder:
    def build_features(self, records: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return list(records)


class AccountsFeatureBuilder:
    def build(self, df: pl.DataFrame) -> pl.DataFrame:
        exprs = []

        if "bank_name" in df.columns:
            exprs.extend(
                [
                    pl.col("bank_name").str.to_lowercase().alias("bank_name_norm"),
                    pl.col("bank_name")
                    .str.split(" #")
                    .list.first()
                    .alias("bank_group"),
                ]
            )
        if "entity_name" in df.columns:
            exprs.append(
                pl.col("entity_name").str.to_lowercase().alias("entity_name_norm")
            )
        if "account_number" in df.columns:
            exprs.extend(
                [
                    pl.col("account_number").str.len_chars().alias("account_number_len"),
                    pl.col("account_number").hash(seed=42).alias("account_hash"),
                ]
            )
        if "entity_id" in df.columns:
            exprs.append(pl.col("entity_id").str.len_chars().alias("entity_id_len"))

        if not exprs:
            return df

        return df.with_columns(exprs)
