from typing import Any, Dict


class NativeAttentionMaskExtractor:
    def extract(self, model_output: Dict[str, Any]) -> Dict[str, Any]:
        return {"attention": []}
