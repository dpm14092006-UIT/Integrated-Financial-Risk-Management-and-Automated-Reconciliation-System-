from pathlib import Path
from typing import Iterable, Dict, Any, Union

import polars as pl


class ParquetDataLakeWriter:
    def write(
        self, records: Union[Iterable[Dict[str, Any]], pl.DataFrame], path: str
    ) -> None:
        output_path = Path(path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        if isinstance(records, pl.DataFrame):
            df = records
        else:
            df = pl.DataFrame(list(records))

        df.write_parquet(str(output_path))
