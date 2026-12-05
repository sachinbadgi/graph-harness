"""Typed Dual-Graph Engine: Zero-copy What/How views and cost-weighted set-cover."""

from typing import Any, Dict, List, Set, Tuple
import networkx as nx

from symphony_svts.graph import build_kg
from symphony_svts.schema import BindingModel, DomainSpec
from symphony_svts.solver import TopologyPattern, TopologySkeleton

WHAT_TYPES: Set[str] = {"Requirement", "Rule", "BusinessEntity", "ConvergenceGate", "ServiceDomain", "AlertBarrier", "ContractState"}
HOW_TYPES: Set[str] = {"AuthSessionState", "ScreenState", "ViewState", "ModalState", "ApiEndpointState", "Endpoint", "ExternalService", "Role", "BatchJobState", "AsyncQueueState"}
HOW_EDGE_COSTS: Dict[str, float] = {"ApiCallEdge": 1.0, "GuardEdge": 0.0, "EnvMutationEdge": 5.0, "UiActionEdge": 10.0}


def build_dual_kg(spec: DomainSpec) -> Tuple[nx.DiGraph, nx.DiGraph]:
    """Builds master graph with typed edge costs and returns zero-copy (G_what, G_how) views."""
    costs = {**HOW_EDGE_COSTS, **(spec.edge_costs or {})}
    g = build_kg(spec.nodes, spec.edges, allow_cycles=True)
    for u, v, data in g.edges(data=True):
        if "cost" not in data:
            t_type = g.nodes[v].get("type", "")
            base = costs.get(data.get("edge_type", ""), 1.0 if t_type in ("Endpoint", "ApiEndpointState") else 10.0)
            actor_u, actor_v = g.nodes[u].get("actor"), g.nodes[v].get("actor")
            data["cost"] = base + (5.0 if actor_u and actor_v and actor_u != actor_v else 0.0)
    return (
        nx.subgraph_view(g, filter_node=lambda n: g.nodes[n].get("type") in WHAT_TYPES),
        nx.subgraph_view(g, filter_node=lambda n: g.nodes[n].get("type", "ViewState") in HOW_TYPES),
    )


def _skeleton_channel(skel: TopologySkeleton) -> str:
    has_ui = any(n.get("type") in ("ViewState", "ScreenState", "ModalState") for n in skel.step_nodes)
    has_api = any(n.get("type") in ("Endpoint", "ApiEndpointState", "ExternalService") for n in skel.step_nodes)
    return "hybrid" if (has_ui and has_api) else ("api" if has_api else "ui")


def minimize_dual_tests(
    g_how: nx.DiGraph, bindings: List[BindingModel], skeletons: List[TopologySkeleton], coverage: str = "edge"
) -> List[TopologySkeleton]:
    """Cost-weighted greedy set-cover over What obligations while retaining all PI barriers."""
    def _ob_keys(b: BindingModel) -> Set[Tuple[str, str, str]]:
        ch = "*" if (b.policy == "any_how" and coverage != "full") else b.channel
        return {(b.what_id, t, ch) for t in b.how_targets} if b.policy == "all_variants" else {(b.what_id, "*", ch)}

    obligations: Set[Tuple[str, str, str]] = set().union(*(_ob_keys(b) for b in bindings)) if bindings else set()
    pi_skels = [s for s in skeletons if s.topology == TopologyPattern.PI]
    pi_edges = set().union(*(s.edges for s in pi_skels)) if pi_skels else set()
    selected: List[TopologySkeleton] = list(pi_skels)
    remaining: List[TopologySkeleton] = []
    for skel in skeletons:
        if skel.topology == TopologyPattern.PI:
            continue
        if "invariant" in skel.answer_set and not (skel.edges <= pi_edges):
            selected.append(skel)
        else:
            remaining.append(skel)

    def _matches(skel: TopologySkeleton) -> Tuple[List[BindingModel], Set[Tuple[str, str, str]]]:
        path_set, ch = set(skel.path), _skeleton_channel(skel)
        matched_b, keys = [], set()
        for b in bindings:
            if not (b.channel in (ch, "hybrid") or ch == "hybrid"):
                continue
            b_ch = "*" if (b.policy == "any_how" and coverage != "full") else b.channel
            if b.policy == "all_variants":
                hits = {(b.what_id, t, b_ch) for t in b.how_targets if t in path_set}
                if hits:
                    matched_b.append(b); keys |= hits
            elif set(b.how_targets).issubset(path_set):
                matched_b.append(b); keys.add((b.what_id, "*", b_ch))
        return matched_b, keys

    for skel in selected:
        obligations -= _matches(skel)[1]

    while obligations and remaining:
        scored = []
        for skel in remaining:
            matched, keys = _matches(skel)
            gain = keys & obligations
            if gain:
                cost = max(g_how.edge_subgraph(skel.edges).size(weight="cost"), 1.0)
                scored.append((len(gain) / cost, skel, matched, gain))
        if not scored:
            break
        _, best, matched, gain = max(scored, key=lambda x: x[0])
        gain_matched = [b for b in matched if _ob_keys(b) & gain]
        invs = [b.invariant for b in gain_matched if b.invariant and not b.inputs]
        if invs:
            best.answer_set["merged_invariants"] = invs
        what_cases = [{"inputs": b.inputs, "invariant": b.invariant} for b in gain_matched if b.inputs]
        if what_cases:
            best.answer_set["what_cases"] = what_cases
        selected.append(best)
        obligations -= gain
        remaining.remove(best)
    return selected


def propagate_what_meta(
    g_what: nx.DiGraph, bindings: List[BindingModel], skeletons: List[TopologySkeleton]
) -> List[TopologySkeleton]:
    """Attaches bound What conditions, constraints, and oracles onto matching How skeletons."""
    for skel in skeletons:
        path_set = set(skel.path)
        meta = [
            {k: g_what.nodes[b.what_id][k] for k in ("conditions", "constraint", "oracle") if k in g_what.nodes[b.what_id]}
            for b in bindings if b.what_id in g_what and set(b.how_targets).issubset(path_set)
        ]
        meta = [m for m in meta if m]
        if meta:
            skel.answer_set["what_meta"] = meta
    return skeletons


def find_unbound_whats(g_what: nx.DiGraph, bindings: List[BindingModel]) -> List[str]:
    """Returns sorted What node IDs that have no BindingModel entry."""
    bound = {b.what_id for b in bindings}
    return sorted(n for n in g_what.nodes() if n not in bound)
