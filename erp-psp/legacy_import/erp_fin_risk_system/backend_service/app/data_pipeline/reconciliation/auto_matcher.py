from typing import List, Dict, Any, Optional


class O1_HashMatcher:
    def __init__(self, key_fields: Optional[List[str]] = None) -> None:
        self._key_fields = key_fields or ["reference", "amount", "currency"]

    def match(
        self, left_records: List[Dict[str, Any]], right_records: List[Dict[str, Any]]
    ) -> Dict[str, List[Dict[str, Any]]]:
        right_index: Dict[str, List[Dict[str, Any]]] = {}
        for record in right_records:
            key = self._build_key(record)
            right_index.setdefault(key, []).append(record)

        matches: List[Dict[str, Any]] = []
        left_only: List[Dict[str, Any]] = []

        for record in left_records:
            key = self._build_key(record)
            if key in right_index:
                right_record = right_index[key].pop(0)
                matches.append({"left": record, "right": right_record, "key": key})
                if not right_index[key]:
                    del right_index[key]
            else:
                left_only.append(record)

        right_only = [item for items in right_index.values() for item in items]

        return {
            "matches": matches,
            "left_only": left_only,
            "right_only": right_only,
        }

    def _build_key(self, record: Dict[str, Any]) -> str:
        values = []
        for field in self._key_fields:
            value = record.get(field)
            if value is None:
                values.append("\x00")  # distinguish missing from empty string
            elif isinstance(value, float):
                values.append(f"{value:.6f}")  # normalize float precision
            else:
                values.append(str(value).strip().lower())
        return "|".join(values)
