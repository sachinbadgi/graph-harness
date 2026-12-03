"""Layer 3: Deterministic execution trace logger for graph traversal events."""

import json
from pathlib import Path
from typing import Any, Dict, List, Optional


class ExecutionTraceLogger:
    """Records node/edge execution events in-memory and optionally flushes to JSONL."""

    def __init__(self, out_path: Optional[str] = None) -> None:
        self.out_path = Path(out_path) if out_path else None
        self.events: List[Dict[str, Any]] = []

    def log(self, kind: str, target: str, status: str = "ok", **meta: Any) -> Dict[str, Any]:
        entry = {"kind": kind, "target": target, "status": status, **meta}
        self.events.append(entry)
        if self.out_path:
            self.out_path.parent.mkdir(parents=True, exist_ok=True)
            with self.out_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry) + "\n")
        return entry
