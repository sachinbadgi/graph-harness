#!/usr/bin/env python3
"""App-agnostic EoG Pre-Code Design Blueprint Generator (What + TestHow -> CodeHow).

Runs BEFORE any application code exists:
1. Extracts SVTS 1p..pi skeletons & TestHow endpoints/views from --spec-dir.
2. Uses local Ollama (qwen4:35b-a3b-q4_K_M) + chosen --stack layer template
   (e.g. python-layered, java-spring-boot) to synthesize a forward CodeHow
   blueprint (Controller -> Service -> Repository/DAO + DesignPatternCheck +
   TechStackGuard + StructuralBudget).
3. Deterministically validates the blueprint (acyclic IMPORTS, no layer-bypass
   edges against TechStackGuard, every TestHow endpoint mapped via IMPLEMENTS).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

import networkx as nx
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from eog_proposer import DEFAULT_MODEL, DEFAULT_OLLAMA_URL, _call_ollama  # noqa: E402
from symphony_svts.codegen import compile_spec  # noqa: E402
from symphony_svts.dual_graph import CODE_HOW_TYPES  # noqa: E402
from symphony_svts.schema import DomainSpec  # noqa: E402
from symphony_svts.tooling.lint import validate_code_how  # noqa: E402

STACK_TEMPLATES: Dict[str, List[str]] = {
    "python-layered": ["Page", "Component", "ApiClient", "Controller", "Service", "Repository", "Schema"],
    "java-spring-boot": ["Page", "Component", "ApiClient", "Controller", "Service", "Repository", "Entity"],
}


def _extract_test_how_context(spec_dir: Path) -> Dict[str, Any]:
    spec, skeletons, _roles = compile_spec(str(spec_dir))
    endpoints = [
        {"id": n["id"], "type": n.get("type"), "method": n.get("method"), "endpoint": n.get("endpoint"), "route": n.get("route")}
        for n in spec.nodes
        if n.get("type") in ("ApiEndpointState", "Endpoint", "ScreenState", "ViewState")
    ]
    what_rules = [
        {"id": n["id"], "type": n.get("type")}
        for n in spec.nodes
        if n.get("type") in ("Requirement", "Rule", "ConvergenceGate")
    ]
    motif_rank = {"pi": 0, "ip": 1, "2i": 2, "3p": 3, "2p": 4, "1p": 5}
    topos = [
        {"topology": sk.topology.value, "path": sk.path}
        for sk in sorted(skeletons, key=lambda s: motif_rank.get(s.topology.value, 9))[:20]
    ]
    return {"endpoints_and_views": endpoints, "what_rules": what_rules[:25], "svts_skeletons": topos}


def _build_prompt(ctx: Dict[str, Any], stack: str, layers: List[str]) -> str:
    ext = ".java" if "java" in stack else ".py"
    return (
        f"You are an EoG Full-Stack Software Architect designing a `{stack}` + Frontend `CodeHow` blueprint BEFORE any code is written.\n"
        f"Target layers (strict top-down order):\n"
        f"- Frontend: Page -> Component -> ApiClient (.tsx/.ts files)\n"
        f"- Backend: Controller -> Service -> Repository -> {layers[-1]} ({ext} files)\n\n"
        "From the What rules, TestHow endpoints/views, and SVTS skeletons below, synthesize:\n"
        "1. `nodes`: ArchModule nodes for BOTH Frontend (`layer: Page|Component|ApiClient`, e.g. `CatalogPage`, `ProductCard`, `ShopApiClient`) "
        "and Backend (`layer: Controller|Service|Repository|...`), PLUS:\n"
        "   - `TechStackGuard` nodes (`id`, `type: 'TechStackGuard'`, `module`, `file`, `should_not_import`: forbidden lower-layer prefixes so Controllers never bypass Services, and UI Components never bypass ApiClient).\n"
        "   - `DesignPatternCheck` nodes (`id`, `type: 'DesignPatternCheck'`, `file`, `required_classes`, `required_base_classes`, `required_calls`).\n"
        "   - `StructuralBudget` node (`id`, `type: 'StructuralBudget'`, `glob: '*{ext}'`, `max_loc`: 400).\n"
        "2. `edges`:\n"
        "   - `IMPLEMENTS` edges from every `ApiEndpointState`/`Endpoint` to its backing `Controller`, AND from every `ScreenState`/`ViewState` to its backing `Page`.\n"
        "   - `IMPORTS` edges strictly following `Page -> Component -> ApiClient` and `Controller -> Service -> Repository` (NO layer bypasses, NO cycles).\n\n"
        'Return JSON: {"nodes": [...], "edges": [{"source": "...", "target": "...", "relation": "IMPLEMENTS|IMPORTS", "edge_type": "IMPLEMENTS|IMPORTS"}]}\n\n'
        f"Specification Context:\n{json.dumps(ctx, indent=2)}"
    )


def _validate_blueprint(nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]], endpoint_ids: set[str]) -> Dict[str, Any]:
    errors: List[str] = []
    node_ids = {n["id"] for n in nodes if n.get("id")}
    arch_ids = {n["id"] for n in nodes if n.get("type") == "ArchModule"}

    # 1. Check IMPORTS DAG & layer bypasses via validate_code_how (edge-based)
    cg = nx.DiGraph()
    implemented: set[str] = set()
    clean_edges: List[Dict[str, Any]] = []
    for e in edges:
        src, tgt = e.get("source"), e.get("target")
        rel = e.get("relation") or e.get("edge_type")
        if not src or not tgt:
            continue
        if rel == "IMPLEMENTS" and src in endpoint_ids and tgt in arch_ids:
            implemented.add(src)
            clean_edges.append({"source": src, "target": tgt, "relation": "IMPLEMENTS", "edge_type": "IMPLEMENTS"})
        elif rel == "IMPORTS" and src in node_ids and tgt in node_ids and src != tgt:
            cg.add_edge(src, tgt)
            clean_edges.append({"source": src, "target": tgt, "relation": "IMPORTS", "edge_type": "IMPORTS"})

    if cg.number_of_edges() and not nx.is_directed_acyclic_graph(cg):
        errors.append("IMPORTS graph contains a dependency cycle")

    # Check TechStackGuard should_not_import against IMPORTS edges
    guard_nodes = [n for n in nodes if n.get("type") in ("ArchModule", "TechStackGuard") and n.get("should_not_import")]
    if guard_nodes:
        guard_spec = DomainSpec(domain="BlueprintCheck", nodes=nodes, edges=clean_edges)
        # Filter to edge-only TechStackGuard checks
        nmap = {x["id"]: x.get("module", x["id"]) for x in nodes}
        for gn in guard_nodes:
            mod_name = gn.get("module")
            matching_arch = [x["id"] for x in nodes if x.get("type") == "ArchModule" and x.get("module") == mod_name]
            targets_to_check = [gn["id"], *matching_arch]
            imp_targets = [e["target"] for e in clean_edges if e["source"] in targets_to_check and e["relation"] == "IMPORTS"]
            for t in imp_targets:
                tmod = nmap.get(t, t)
                if any(tmod == p.rstrip(".*") or tmod.startswith(p.rstrip("*")) for p in gn.get("should_not_import", [])):
                    errors.append(f"{gn['id']}: forbidden IMPORTS edge to {tmod}")

    unmapped = sorted(endpoint_ids - implemented)
    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "clean_edges": clean_edges,
        "endpoint_coverage": round((len(endpoint_ids) - len(unmapped)) / len(endpoint_ids), 3) if endpoint_ids else 1.0,
        "unmapped_endpoints": unmapped,
        "import_edges": cg.number_of_edges(),
        "implements_edges": len(implemented),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Pre-code EoG CodeHow Blueprint Generator.")
    parser.add_argument("--spec-dir", required=True, help="Spec dir with what*.yaml + how*.yaml")
    parser.add_argument("--stack", default="java-spring-boot", choices=sorted(STACK_TEMPLATES))
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--ollama-url", default=DEFAULT_OLLAMA_URL)
    parser.add_argument("--out-yaml", default=None)
    args = parser.parse_args()

    spec_dir = Path(args.spec_dir).resolve()
    layers = STACK_TEMPLATES[args.stack]
    ctx = _extract_test_how_context(spec_dir)
    endpoint_ids = {e["id"] for e in ctx["endpoints_and_views"]}

    raw = _call_ollama(args.ollama_url, args.model, [
        {"role": "system", "content": "Respond ONLY with valid JSON. No markdown fences."},
        {"role": "user", "content": _build_prompt(ctx, args.stack, layers)},
    ])

    nodes = [n for n in (raw.get("nodes") or []) if n.get("id") and n.get("type") in CODE_HOW_TYPES]
    edges = raw.get("edges") or []
    report = _validate_blueprint(nodes, edges, endpoint_ids)

    blueprint = {
        "domain": f"{spec_dir.name}CodeHowDesign",
        "stack": args.stack,
        "layers": layers,
        "nodes": nodes,
        "edges": report.pop("clean_edges"),
    }

    out_path = Path(args.out_yaml) if args.out_yaml else Path("build/eog_design") / spec_dir.name / "code_how_design.yaml"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(yaml.safe_dump(blueprint, sort_keys=False), encoding="utf-8")

    print(json.dumps({
        "blueprint_path": str(out_path),
        "stack": args.stack,
        "code_how_nodes": len(nodes),
        **report,
    }, indent=2))
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
