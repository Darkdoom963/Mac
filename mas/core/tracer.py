from __future__ import annotations

import json
from typing import Any, Dict, List


class Tracer:
    """Единая трасса выполнения (основа для ЛР4). Поле now выставляет Simulation."""

    def __init__(self) -> None:
        self.events: List[Dict[str, Any]] = []
        self.now: int = 0

    def log(self, kind: str, **data: Any) -> None:
        self.events.append({"t": self.now, "kind": kind, **data})

    def of_kind(self, kind: str) -> List[Dict[str, Any]]:
        return [e for e in self.events if e["kind"] == kind]

    def dump_jsonl(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as fh:
            for e in self.events:
                fh.write(json.dumps(e, ensure_ascii=False, default=str) + "\n")