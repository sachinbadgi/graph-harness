"""Schema-agnostic OMG IFML / W3C ARIA design-time advisor."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional
import yaml

from symphony_svts.advisors import resolve_plugin_bindings
from symphony_svts.schema import DomainSpec, read_yaml

DEFAULT_IFML_PATTERNS_PATH = (
    Path(__file__).resolve().parents[3] / "standards" / "ifml" / "ifml_patterns.yaml"
)
_UI_STATE_TYPES = ("ScreenState", "ViewState")


class UxIfmlAdvisor:
    """Checks UI ScreenState/ViewState specs against OMG IFML and WAI-ARIA basics."""

    def __init__(self, patterns_path: Optional[Path] = None) -> None:
        self.patterns_path = Path(patterns_path) if patterns_path is not None else DEFAULT_IFML_PATTERNS_PATH

    def _load_patterns(self, root: Optional[Path] = None) -> Dict[str, Dict[str, Any]]:
        candidate = (
            Path(root) / "standards" / "ifml" / "ifml_patterns.yaml"
            if root is not None
            else self.patterns_path
        )
        if not candidate.is_file():
            return {}
        try:
            raw = read_yaml(candidate)
        except (OSError, yaml.YAMLError):
            return {}
        patterns = raw.get("patterns")
        return dict(patterns) if isinstance(patterns, dict) else {}

    def guide(self, spec: DomainSpec, root: Optional[Path] = None) -> List[str]:
        """Provide IFML pattern and ARIA observability recommendations."""
        bindings = resolve_plugin_bindings(spec, "ux_ifml")
        patterns = self._load_patterns(root)
        tips: List[str] = []
        bound_pattern = bindings.get("pattern")
        if bound_pattern and bound_pattern in patterns:
            summary = patterns[bound_pattern].get("summary", "")
            tips.append(f"ux_ifml: pattern {bound_pattern!r} — {summary}".rstrip())
        elif patterns:
            tips.append(f"ux_ifml: select an IFML pattern via params.design.ux_ifml_bindings.pattern ({', '.join(sorted(patterns))})")
        else:
            tips.append("ux_ifml: IFML catalog unavailable offline; applying baseline ARIA/route checks")
        ui_nodes = [n for n in spec.nodes if n.get("type") in _UI_STATE_TYPES and not n.get("deferred")]
        missing_aria = [n.get("id", "<unknown>") for n in ui_nodes if not n.get("aria_snapshot")]
        missing_route = [n.get("id", "<unknown>") for n in ui_nodes if not n.get("route")]
        if missing_aria:
            tips.append(f"ux_ifml: add semantic 'aria_snapshot' headings to: {', '.join(missing_aria)}")
        if missing_route:
            tips.append(f"ux_ifml: declare 'route' on UI states: {', '.join(missing_route)}")
        return tips

    def check(self, spec: DomainSpec, root: Optional[Path] = None) -> List[str]:
        """Flag ScreenState/ViewState nodes missing ``aria_snapshot`` or ``route``."""
        bindings = resolve_plugin_bindings(spec, "ux_ifml")
        patterns = self._load_patterns(root)
        findings: List[str] = []
        bound_pattern = bindings.get("pattern")
        if bound_pattern and patterns and bound_pattern not in patterns:
            findings.append(
                f"ux_ifml: unknown IFML pattern {bound_pattern!r}; available: {', '.join(sorted(patterns))}"
            )
        for node in spec.nodes:
            ntype = node.get("type")
            if ntype not in _UI_STATE_TYPES or node.get("deferred"):
                continue
            nid = node.get("id", "<unknown>")
            if not node.get("aria_snapshot"):
                findings.append(f"ux_ifml: {ntype} {nid!r} is missing 'aria_snapshot'")
            if not node.get("route"):
                findings.append(f"ux_ifml: {ntype} {nid!r} is missing 'route'")
        return findings


def register_ux_ifml_advisor(patterns_path: Optional[Path] = None) -> UxIfmlAdvisor:
    """Factory entry point returning a configured ``UxIfmlAdvisor`` instance."""
    return UxIfmlAdvisor(patterns_path=patterns_path)


__all__ = [
    "DEFAULT_IFML_PATTERNS_PATH",
    "UxIfmlAdvisor",
    "register_ux_ifml_advisor",
]
