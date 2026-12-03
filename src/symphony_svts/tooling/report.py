"""Developer tooling: CI/CD JSON & HTML traceability report with min-cut diagnostics."""

import html
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from symphony_svts.graph import build_kg, diagnose_failure
from symphony_svts.schema import DomainSpec
from symphony_svts.solver import TopologySkeleton


def write_svts_report(
    spec: DomainSpec,
    skeletons: List[TopologySkeleton],
    failed_nodes: Optional[List[str]] = None,
    out_dir: str = "build/reports",
) -> Dict[str, Path]:
    """Writes svts-report.json and svts-report.html with Story/Binding <-> Edge <-> Test traceability."""
    g = build_kg(spec.nodes, spec.edges, allow_cycles=True)
    roots = [n for n in g if g.in_degree(n) == 0]
    diags = {fn: diagnose_failure(g, fn, roots[0]) for fn in (failed_nodes or []) if roots and fn in g}
    rows = [
        {"test": f"test_svts_{s.topology.value}_{s.name}", "topology": s.topology.value, "path": s.path, "edges": [list(e) for e in s.edges]}
        for s in skeletons
    ]
    payload = {"domain": spec.domain, "bindings": len(spec.bindings), "tests": rows, "diagnostics": diags}
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    json_path, html_path = out / "svts-report.json", out / "svts-report.html"
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tr = "".join(f"<tr><td>{html.escape(r['test'])}</td><td>{r['topology']}</td><td>{' -> '.join(map(html.escape, r['path']))}</td></tr>" for r in rows)
    html_path.write_text(f"<html><body><h1>{html.escape(spec.domain)}</h1><table>{tr}</table></body></html>", encoding="utf-8")
    return {"json": json_path, "html": html_path}
