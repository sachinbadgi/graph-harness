"""Layer 3: Runtime execution context and trace/state vector logging."""

from typing import Any, Dict, List


class ExecutionTraceLogger:
    """Logs graph-level traversal events alongside Playwright traces."""

    def __init__(self) -> None:
        self.events: List[Dict[str, Any]] = []

    def record_step(self, edge: str, status: str, state_vector: Dict[str, Any]) -> None:
        self.events.append({"edge": edge, "status": status, "state_vector": state_vector})
