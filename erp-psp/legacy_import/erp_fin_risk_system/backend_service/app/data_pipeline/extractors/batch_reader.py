from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    import polars as pl


class PolarsBatchReader:
    def read_csv(
        self,
        path: str,
        infer_schema_length: int = 5000,
        ignore_errors: bool = False,
        encoding: Optional[str] = None,
    ) -> "pl.DataFrame":
        import polars as pl

        return pl.read_csv(
            path,
            infer_schema_length=infer_schema_length,
            ignore_errors=ignore_errors,
            encoding=encoding,
        )

    def scan_csv(
        self,
        path: str,
        infer_schema_length: int = 5000,
        ignore_errors: bool = False,
        encoding: Optional[str] = None,
    ) -> "pl.LazyFrame":
        import polars as pl

        return pl.scan_csv(
            path,
            infer_schema_length=infer_schema_length,
            ignore_errors=ignore_errors,
            encoding=encoding,
        )

    def read_parquet(self, path: str) -> "pl.DataFrame":
        import polars as pl

        return pl.read_parquet(path)
