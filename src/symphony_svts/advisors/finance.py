"""Lightweight opt-in design-time advisor for finance specs."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from symphony_svts.advisors import resolve_plugin_bindings
from symphony_svts.schema import DomainSpec


class FinanceAdvisor:
    """Reads ``params.design.finance_bindings`` to guide and check finance specs."""

    def guide(self, spec: DomainSpec) -> List[str]:
        bindings = resolve_plugin_bindings(spec, "finance")
        if bindings:
            pairs = ", ".join(f"{k}={v}" for k, v in sorted(bindings.items()))
            return [f"finance: active design bindings ({pairs})"]
        return ["finance: declare standard mappings under params.design.finance_bindings"]

    def check(self, spec: DomainSpec, root: Optional[Path] = None) -> List[str]:
        bindings = resolve_plugin_bindings(spec, "finance")
        return [
            f"finance: empty binding value for {k!r} in params.design.finance_bindings"
            for k, v in sorted(bindings.items())
            if not str(v).strip()
        ]


def register_finance_advisor() -> FinanceAdvisor:
    """Entry-point factory returning a ``FinanceAdvisor`` instance."""
    return FinanceAdvisor()


__all__ = ["FinanceAdvisor", "register_finance_advisor"]
