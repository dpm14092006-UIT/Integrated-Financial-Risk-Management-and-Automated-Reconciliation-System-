from typing import List

import polars as pl


class TransactionsFeatureBuilder:
    def build(self, df: pl.DataFrame) -> pl.DataFrame:
        exprs: List[pl.Expr] = []

        if "amount" in df.columns:
            exprs.extend(
                [
                    pl.col("amount").log1p().alias("amount_log"),
                    pl.when(pl.col("amount") < 1000)
                    .then(pl.lit("SMALL"))
                    .when(pl.col("amount") < 10000)
                    .then(pl.lit("MEDIUM"))
                    .otherwise(pl.lit("LARGE"))
                    .alias("amount_bucket"),
                ]
            )
        if "reference" in df.columns:
            exprs.append(
                (pl.col("reference").is_not_null() & (pl.col("reference") != ""))
                .alias("has_reference")
            )
        if "event_ts" in df.columns:
            parsed = pl.col("event_ts").str.strptime(pl.Datetime, strict=False)
            exprs.append(parsed.alias("event_ts_parsed"))
            exprs.append(parsed.dt.hour().alias("event_hour"))
        if "sender_account" in df.columns and "receiver_account" in df.columns:
            exprs.append(
                pl.concat_str(
                    [pl.col("sender_account"), pl.col("receiver_account")],
                    separator="->",
                ).alias("sender_receiver_pair")
            )

        if not exprs:
            return df

        return df.with_columns(exprs)
