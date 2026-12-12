import json
from pathlib import Path
from .models import Grade


class JsonProvider:
    """A replaceable adapter for a complete, authorized export or synthetic fixture."""
    def __init__(self, path: Path):
        self.path = path

    def fetch(self) -> list[Grade]:
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            raise ValueError("Expected grade list")
        return [Grade(**row) for row in raw]
