"""Typed Dual-Graph Engine: Zero-copy What/How views and cost-weighted set-cover."""

import copy
from dataclasses import dataclass, field
from importlib import import_module
from importlib.metadata import entry_points
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple
import networkx as nx

from symphony_svts.graph import build_kg
from symphony_svts.schema import BindingModel, DomainSpec, merge_specs
from symphony_svts.solver import TopologyPattern, TopologySkeleton

CORE_WHAT_TYPES: Set[str] = {"Requirement", "Rule", "BusinessEntity", "ConvergenceGate", "AlertBarrier"}
WHAT_TYPES: Set[str] = set(CORE_WHAT_TYPES)
API_TYPES: Set[str] = {"Endpoint", "ApiEndpointState"}
UI_TYPES: Set[str] = {"ViewState", "ScreenState", "ModalState"}
HOW_TYPES: Set[str] = {"AuthSessionState", "ExternalService", "Role", "BatchJobState", "AsyncQueueState"} | API_TYPES | UI_TYPES
CODE_HOW_TYPES: Set[str] = {"ArchModule", "TechStackGuard", "DesignPatternCheck", "StructuralBudget"}
HOW_EDGE_COSTS: Dict[str, float] = {"ApiCallEdge": 1.0, "GuardEdge": 0.0, "EnvMutationEdge": 5.0, "UiActionEdge": 10.0}


@dataclass
class TypeRegistry:
    """Extensible What/TestHow/CodeHow node-type and edge-cost registry."""
    what_types: Set[str] = field(default_factory=lambda: set(WHAT_TYPES))
    how_types: Set[str] = field(default_factory=lambda: set(HOW_TYPES))
    code_how_types: Set[str] = field(default_factory=lambda: set(CODE_HOW_TYPES))
    edge_costs: Dict[str, float] = field(default_factory=lambda: dict(HOW_EDGE_COSTS))
    spec_hooks: List[Any] = field(default_factory=list)
    lint_hooks: List[Any] = field(default_factory=list)
    scaffold_hooks: List[Any] = field(default_factory=list)
    node_fixtures: Dict[str, List[str]] = field(default_factory=dict)
    role_type: str = "Role"
    ui_types: Set[str] = field(default_factory=lambda: UI_TYPES | {"Screen", "Role", "Actor"})
    api_types: Set[str] = field(default_factory=lambda: set(API_TYPES))


def load_plugins(refs: Iterable[str] = (), behavior_reg: Any = None, type_reg: Optional[TypeRegistry] = None, trusted_prefixes: Optional[Tuple[str, ...]] = None) -> Tuple[Any, TypeRegistry]:
    """Loads opted-in plugins from entry_points('symphony_svts.domains') or 'mod:fn' refs."""
    treg, req = type_reg or TypeRegistry(), list(refs)
    if not req: return behavior_reg, treg
    eps = {ep.name: ep for ep in entry_points(group="symphony_svts.domains")}
    for ref in req:
        if ":" in ref:
            mod, fn = ref.split(":", 1)
            if trusted_prefixes is not None and not mod.startswith(trusted_prefixes): raise ValueError(f"Untrusted plugin module {mod!r}; allowed prefixes: {trusted_prefixes}")
            getattr(import_module(mod), fn)(behavior_reg, treg)
        elif (ep := eps.get(ref)) is not None:
            ep_mod = ep.value.split(":", 1)[0]
            if trusted_prefixes is not None and not ep_mod.startswith(trusted_prefixes): raise ValueError(f"Untrusted plugin entry point {ep_mod!r}; allowed prefixes: {trusted_prefixes}")
            ep.load()(behavior_reg, treg)
    return behavior_reg, treg


def build_dual_kg(
    spec: DomainSpec,
    extra_what_types: Optional[Set[str]] = None,
    types: Optional[TypeRegistry] = None,
    epoch_id: Optional[str] = None,
) -> Tuple[nx.DiGraph, nx.DiGraph]:
    """Builds master graph with typed edge costs and returns zero-copy (G_what, G_how) views."""
    treg = types or TypeRegistry()
    what_types = treg.what_types | (extra_what_types or set())
    costs = {**treg.edge_costs, **(spec.edge_costs or {})}
    g = build_kg(spec.nodes, spec.edges, allow_cycles=True)
    for u, v, data in g.edges(data=True):
        if "cost" not in data:
            base = costs.get(data.get("edge_type", ""), 1.0 if g.nodes[v].get("type", "") in treg.api_types else 10.0)
            actor_u, actor_v = g.nodes[u].get("actor"), g.nodes[v].get("actor")
            data["cost"] = base + (5.0 if actor_u and actor_v and actor_u != actor_v else 0.0)
    g_what = nx.subgraph_view(g, filter_node=lambda n: g.nodes[n].get("type") in what_types)
    g_how = nx.subgraph_view(g, filter_node=lambda n: g.nodes[n].get("type") in treg.how_types)
    if epoch_id is None:
        return g_what, g_how
    from symphony_svts.temporal import build_when_kg, slice_for_epoch
    return slice_for_epoch(g_what, g_how, epoch_id=epoch_id, g_when=build_when_kg(spec.nodes, spec.edges))


def _skeleton_channel(skel: TopologySkeleton) -> str:
    has_ui = any(n.get("type") in UI_TYPES for n in skel.step_nodes)
    has_api = any(n.get("type") in (API_TYPES | {"ExternalService", "BatchJobState", "AsyncQueueState"}) for n in skel.step_nodes)
    return "hybrid" if (has_ui and has_api) else ("api" if has_api else "ui")


def _ob_keys(b: BindingModel, coverage: str = "edge") -> Set[Tuple[str, str, str, str]]:
    if b.channel == "code":
        return set()
    ch, wk = ("*" if (b.policy == "any_how" and coverage != "full") else b.channel), (b.when_id or "*")
    return {(b.what_id, t, ch, wk) for t in b.how_targets} if b.policy == "all_variants" else {(b.what_id, "*", ch, wk)}


def match_binding(b: BindingModel, skel: TopologySkeleton, coverage: str = "edge", g_what: Optional[nx.DiGraph] = None) -> Set[Tuple[str, str, str, str]]:
    """Returns obligation keys of BindingModel satisfied by skel."""
    path_set, ch = set(skel.path), _skeleton_channel(skel)
    if not (b.channel in (ch, "hybrid") or ch == "hybrid"): return set()
    if g_what is not None and b.what_id in g_what and {"constraint", "oracle"} <= g_what.nodes[b.what_id].keys() and (not skel.path or skel.path[-1] not in b.how_targets): return set()
    b_ch, wk = ("*" if (b.policy == "any_how" and coverage != "full") else b.channel), (b.when_id or "*")
    return {(b.what_id, t, b_ch, wk) for t in b.how_targets if t in path_set} if b.policy == "all_variants" else ({(b.what_id, "*", b_ch, wk)} if set(b.how_targets).issubset(path_set) else set())


def minimize_dual_tests(
    g_how: nx.DiGraph, bindings: List[BindingModel], skeletons: List[TopologySkeleton], coverage: str = "edge", g_what: Optional[nx.DiGraph] = None
) -> List[TopologySkeleton]:
    """Cost-weighted greedy set-cover over What obligations while retaining all PI barriers."""
    obligations: Set[Tuple[str, str, str, str]] = set().union(*(_ob_keys(b, coverage) for b in bindings)) if bindings else set()
    pi_skels = [s for s in skeletons if s.topology == TopologyPattern.PI]
    pi_edges = set().union(*(s.edges for s in pi_skels)) if pi_skels else set()
    selected = list(pi_skels) + [s for s in skeletons if s.topology != TopologyPattern.PI and "invariant" in s.answer_set and not (s.edges <= pi_edges)]
    sel_set = set(selected)
    remaining = [s for s in skeletons if s not in sel_set]

    def _matches(skel: TopologySkeleton) -> Tuple[List[BindingModel], Set[Tuple[str, str, str, str]]]:
        hits = [(b, k) for b in bindings if (k := match_binding(b, skel, coverage, g_what=g_what))]
        return [b for b, _ in hits], set().union(*(k for _, k in hits)) if hits else set()

    for skel in selected:
        obligations -= _matches(skel)[1]

    cached = [(s, *_matches(s), max(sum(g_how.edges[e].get("cost", 1.0) for e in s.edges if g_how.has_edge(*e)), 1.0)) for s in remaining]
    while obligations and cached:
        scored = [(len(gain) / cost, s, matched, gain, idx) for idx, (s, matched, keys, cost) in enumerate(cached) if (gain := keys & obligations)]
        if not scored:
            break
        _, best, matched, gain, best_idx = max(scored, key=lambda x: x[0])
        best = copy.copy(best); best.answer_set = {**best.answer_set}
        gain_matched = [b for b in matched if _ob_keys(b, coverage) & gain]
        invs = [b.invariant for b in gain_matched if b.invariant and not b.inputs]
        if invs:
            best.answer_set["merged_invariants"] = [*best.answer_set.get("merged_invariants", []), *invs]
        what_cases = [{"inputs": b.inputs, "invariant": b.invariant, **({"when_id": b.when_id} if b.when_id else {})} for b in gain_matched if b.inputs or b.when_id]
        if what_cases:
            best.answer_set["what_cases"] = what_cases
        selected.append(best); obligations -= gain; cached.pop(best_idx)
    return selected


def propagate_what_meta(g_what: nx.DiGraph, bindings: List[BindingModel], skeletons: List[TopologySkeleton]) -> List[TopologySkeleton]:
    """Attaches bound What conditions, constraints, and oracles onto matching How skeletons."""
    for skel in skeletons:
        ps = set(skel.path)
        meta = [m for b in bindings if b.what_id in g_what and set(b.how_targets).issubset(ps) and (not ({"constraint", "oracle"} <= g_what.nodes[b.what_id].keys()) or (skel.path and skel.path[-1] in b.how_targets)) and (m := {k: g_what.nodes[b.what_id][k] for k in ("conditions", "constraint", "oracle", "factors", "derived_from", "when_id") if k in g_what.nodes[b.what_id]})]
        if meta: skel.answer_set["what_meta"] = meta
    return skeletons


def find_unbound_whats(g_what: nx.DiGraph, bindings: List[BindingModel]) -> List[str]:
    """Returns sorted What node IDs that have no BindingModel entry."""
    bound = {b.what_id for b in bindings}
    return sorted(n for n in g_what.nodes() if n not in bound)


def detect_anupalabdhi_samsaya(g_what: nx.DiGraph, default_roles: Tuple[str, ...] = (), bindings: Optional[List[BindingModel]] = None) -> List[Dict[str, Any]]:
    """Anupalabdhi: flags What nodes missing expected_roles (or default_roles) as structured SAMSAYA gaps."""
    doubts: List[Dict[str, Any]] = []
    bmap: Dict[str, List[BindingModel]] = {}
    for b in (bindings or []): bmap.setdefault(b.what_id, []).append(b)
    for nid, nd in sorted(g_what.nodes(data=True)):
        expected = tuple(nd.get("expected_roles") or default_roles)
        if not expected: continue
        present = {str(ed.get("role", "")) for _, _, ed in g_what.out_edges(nid, data=True) if ed.get("role")} | {r for r in expected if nd.get(r)}
        bs = bmap.get(nid, [])
        if any(b.invariant for b in bs): present.add("invariant")
        if any(b.how_targets for b in bs): present.add("actor")
        missing = [r for r in expected if r not in present]
        if missing: doubts.append({"node_id": nid, "memory_tier": "SAMSAYA", "missing_roles": missing})
    return doubts


def inherit_samanya(base_spec: DomainSpec, feature_spec: DomainSpec) -> DomainSpec:
    """Sāmānya-Viśeṣa merge: flows base/standard What defaults into feature_spec with local overrides."""
    return merge_specs(base_spec, feature_spec, domain=feature_spec.domain, strict=False)


def build_code_how_kg(spec: DomainSpec, types: Optional[TypeRegistry] = None) -> nx.DiGraph:
    """Returns a zero-copy subgraph view over CODE_HOW_TYPES (ArchModule, TechStackGuard, DesignPatternCheck, StructuralBudget)."""
    treg = types or TypeRegistry()
    g = build_kg(spec.nodes, spec.edges, allow_cycles=True)
    return nx.subgraph_view(g, filter_node=lambda n: g.nodes[n].get("type") in treg.code_how_types)
