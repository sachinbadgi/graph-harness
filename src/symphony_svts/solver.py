"""Layer 1: Symbolically Verifiable Topology Synthesis (SVTS) Engine."""

from enum import Enum
from itertools import combinations, product
from typing import Any, Dict, List, Set, Tuple
import networkx as nx


class TopologyPattern(str, Enum):
    """The 6 canonical reasoning topology motifs from EoG §3.3."""
    ONE_P = "1p"
    TWO_P = "2p"
    THREE_P = "3p"
    TWO_I = "2i"
    IP = "ip"
    PI = "pi"


class TopologySkeleton:
    """Represents a synthesized topology skeleton with its grounded path and answer set A*."""
    def __init__(
        self, topology: TopologyPattern, name: str, path: List[str],
        edges: Set[Tuple[str, str]], answer_set: Dict[str, Any],
        step_nodes: List[Dict[str, Any]] = None,
    ):
        self.topology, self.name, self.path = topology, name, path
        self.edges, self.answer_set = edges, answer_set
        self.step_nodes = step_nodes or []


def sample_topologies(g: nx.DiGraph) -> List[TopologySkeleton]:
    """Samples all 6 canonical topology patterns from the requirements graph."""
    skeletons: List[TopologySkeleton] = []

    def steps(nodes: List[str]) -> List[Dict[str, Any]]:
        return [{"id": n, **g.nodes[n]} for n in nodes]

    # 1. 1p: Atomic projection
    for u, v in g.edges():
        data = g.get_edge_data(u, v, default={})
        skeletons.append(TopologySkeleton(
            TopologyPattern.ONE_P, f"{u}_{v}", [u, v], {(u, v)},
            {"target": v, **g.nodes[v], **data}, steps([u, v])
        ))

    # 2. 2p & 3p: Chains
    for s, t in product(g.nodes(), repeat=2):
        if s != t:
            for path in nx.all_simple_paths(g, s, t, cutoff=3):
                edges = {(path[i], path[i+1]) for i in range(len(path)-1)}
                pat = TopologyPattern.TWO_P if len(path) == 3 else (TopologyPattern.THREE_P if len(path) == 4 else None)
                if pat:
                    skeletons.append(TopologySkeleton(
                        pat, f"{path[0]}_to_{path[-1]}", path, edges,
                        {"target": path[-1], **g.nodes[path[-1]]}, steps(path)
                    ))

    # 3. 2i & ip: Convergent intersections
    for target in g.nodes():
        preds = list(g.predecessors(target))
        if len(preds) >= 2:
            for p1, p2 in combinations(preds, 2):
                e2i = {(p1, target), (p2, target)}
                skeletons.append(TopologySkeleton(
                    TopologyPattern.TWO_I, f"intersect_{p1}_{p2}_at_{target}",
                    [p1, p2, target], e2i, {"target": target, **g.nodes[target]}, steps([p1, p2, target])
                ))
                for succ in g.successors(target):
                    skeletons.append(TopologySkeleton(
                        TopologyPattern.IP, f"ip_{p1}_{p2}_to_{succ}",
                        [p1, p2, target, succ], e2i | {(target, succ)},
                        {"target": succ, **g.nodes[succ]}, steps([p1, p2, target, succ])
                    ))

    # 4. pi: Security barriers / negation / invariant constraints
    for u, v in g.edges():
        data = g.get_edge_data(u, v, default={})
        rel = data.get("relation", "")
        if data.get("negation") or "invariant" in data or rel.startswith("BLOCKED") or rel.startswith("DENIED"):
            skeletons.append(TopologySkeleton(
                TopologyPattern.PI, f"pi_{u}_{v}", [u, v], {(u, v)},
                {"target": v, "blocked": True, **data}, steps([u, v])
            ))

    return skeletons


def minimize_tests(g: nx.DiGraph, skeletons: List[TopologySkeleton]) -> List[TopologySkeleton]:
    """SVTS Spec §10: Minimizes test suite via greedy edge set-cover."""
    uncovered, selected = set(g.edges()), []
    for skel in skeletons:
        if skel.topology == TopologyPattern.PI or "invariant" in skel.answer_set:
            selected.append(skel)
            uncovered -= skel.edges
    for skel in sorted(skeletons, key=lambda s: len(s.edges & uncovered), reverse=True):
        if skel.edges & uncovered:
            selected.append(skel)
            uncovered -= skel.edges
        if not uncovered:
            break
    return selected


def compute_coverage(g: nx.DiGraph, skeletons: List[TopologySkeleton]) -> Dict[str, Any]:
    """SVTS Spec §8 & §10: Computes coverage metrics across nodes, edges, and topologies."""
    nodes = set().union(*(set(s.path) for s in skeletons)) if skeletons else set()
    edges = set().union(*(s.edges for s in skeletons)) if skeletons else set()
    num_nodes, num_edges = g.number_of_nodes(), g.number_of_edges()
    return {
        "node_coverage": len(nodes) / num_nodes if num_nodes else 1.0,
        "edge_coverage": len(edges) / num_edges if num_edges else 1.0,
        "topologies": sorted(list({s.topology.value for s in skeletons})),
        "count": len(skeletons),
    }


def compute_prime_paths(g: nx.DiGraph) -> List[List[str]]:
    """SVTS Spec v2.4 (Ammann-Offutt): Computes maximal simple paths (Prime Paths)."""
    prime = [p for s in g.nodes() for t in g.nodes() if s != t for p in nx.all_simple_paths(g, s, t)]
    for c in nx.simple_cycles(g):
        for i in range(len(c)):
            rot = c[i:] + c[:i]
            prime.append(rot + [rot[0]])
    prime.sort(key=len, reverse=True)
    maximal: List[List[str]] = []
    for p in prime:
        p_t = tuple(p)
        if not any(len(p_t) < len(m) and any(m[i : i + len(p_t)] == p for i in range(len(m) - len(p_t) + 1)) for m in maximal) and p not in maximal:
            maximal.append(p)
    return maximal


def analyze_cartesian_completeness(
    roles: List[str], states: List[str], actions: List[str], edges: List[Dict[str, Any]]
) -> Dict[str, Any]:
    """SVTS Spec v2.4: Computes |R| x |S| x |A| Cartesian completeness and flags gaps."""
    specified = set()
    for e in edges:
        r, s, a = e.get("role") or e.get("actor"), e.get("source"), e.get("action") or e.get("relation")
        for ro in ([r] if r else roles):
            if s and a:
                specified.add((ro, s, a))
    total = len(roles) * len(states) * len(actions)
    gaps = [(ro, st, ac) for ro in roles for st in states for ac in actions if (ro, st, ac) not in specified]
    return {
        "total_combinations": total,
        "specified_combinations": total - len(gaps),
        "density_score": (total - len(gaps)) / total if total else 1.0,
        "gaps": gaps,
    }


def verify_state_observability(
    nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]]
) -> Dict[str, Any]:
    """SVTS Spec v2.4 (Chow's W-Method): Ensures every state transition has an observable delta."""
    nmap = {n["id"]: n for n in nodes}
    silent = [
        (e.get("source"), e.get("target")) for e in edges
        if not (
            e.get("observable_delta")
            or e.get("invariant")
            or (nmap.get(e.get("source"), {}).get("aria_snapshot") != nmap.get(e.get("target"), {}).get("aria_snapshot") and nmap.get(e.get("target"), {}).get("aria_snapshot"))
            or (nmap.get(e.get("source"), {}).get("route") != nmap.get(e.get("target"), {}).get("route") and nmap.get(e.get("target"), {}).get("route"))
        )
    ]
    obs = len(edges) - len(silent)
    return {
        "total_edges": len(edges),
        "observable_edges": obs,
        "observability_score": obs / len(edges) if edges else 1.0,
        "silent_transitions": silent,
    }
