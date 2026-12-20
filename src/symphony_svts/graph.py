"""Layer 1: Knowledge Graph Engine built on networkx.DiGraph."""

from typing import Any, Dict, List, Sequence, Tuple, Union
import networkx as nx


class CycleDetectedError(ValueError):
    """Raised when the requirements graph contains cycles."""


def build_kg(nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]], allow_cycles: bool = False) -> nx.DiGraph:
    """Builds an in-memory DiGraph from node and edge dictionaries."""
    g = nx.DiGraph()
    for node in nodes: g.add_node(node["id"], **{k: v for k, v in node.items() if k != "id"})
    for edge in edges: g.add_edge(edge["source"], edge["target"], **{k: v for k, v in edge.items() if k not in ("source", "target")})
    if not allow_cycles: validate_dag(g)
    return g


def validate_dag(g: nx.DiGraph) -> None:
    """Validates that the requirements graph is a Directed Acyclic Graph (DAG)."""
    if not nx.is_directed_acyclic_graph(g):
        cycle = nx.find_cycle(g)
        raise CycleDetectedError(f"Requirements graph contains a cycle: {cycle}")


def diagnose_failure(g: nx.DiGraph, failed_node: str, root_node: str) -> Dict[str, Any]:
    """SVTS Spec §8: Min-cut fault isolation for post-failure diagnostics."""
    for u, v in g.edges(): g[u][v].setdefault("capacity", 1)
    cut_value, (reachable, unreachable) = nx.minimum_cut(g, root_node, failed_node)
    cut_edges = [(u, v) for u in reachable for v in g.successors(u) if v in unreachable]
    return {"cut_value": cut_value, "critical_edges": cut_edges, "isolated_nodes": list(unreachable)}


def verify_dominator_guards(g: nx.DiGraph, entry: str, guards: Sequence[str], targets: Sequence[str]) -> Dict[str, Any]:
    """Proves via Lengauer-Tarjan dominators that every path from entry to targets passes through a guard."""
    if entry not in g: return {"is_guarded": False, "unguarded": list(targets)}
    doms, gset = nx.immediate_dominators(g, entry), set(guards)
    def _has_guard(n: str) -> bool:
        cur = n
        while cur in doms and cur != entry:
            if cur in gset: return True
            nxt = doms[cur]
            if nxt == cur: break
            cur = nxt
        return entry in gset
    unguarded = [t for t in targets if t in doms and not _has_guard(t)]
    return {"is_guarded": not unguarded, "unguarded": unguarded}


def verify_liveness(g: nx.DiGraph, compliant_state: Union[str, Sequence[str]]) -> Dict[str, Any]:
    """SVTS Spec v2.4: Proves liveness and absence of dead-end trap states using reachability."""
    targets = [compliant_state] if isinstance(compliant_state, str) else list(compliant_state)
    sink_nodes = [n for n in g.nodes() if g.out_degree(n) == 0 and not g.nodes[n].get("is_terminal")]
    can_reach = set().union(*(nx.ancestors(g, t) | {t} for t in targets if t in g))
    unrecoverable = [n for n in g.nodes() if n not in can_reach]
    return {"is_live": len(sink_nodes) == 0 and len(unrecoverable) == 0, "sink_nodes": sink_nodes, "unrecoverable_states": unrecoverable}


def validate_entity_fsm(states: List[str], transitions: List[Tuple[str, str]], terminal_state: str) -> Dict[str, Any]:
    """Validates BusinessEntity FSM states and transitions by reusing verify_liveness()."""
    state_set = set(states); unknown = sorted({s for u, v in transitions for s in (u, v) if s not in state_set})
    g = nx.DiGraph()
    for s in states: g.add_node(s, is_terminal=(s == terminal_state))
    g.add_edges_from((u, v) for u, v in transitions if u in state_set and v in state_set)
    live = verify_liveness(g, terminal_state)
    return {**live, "unknown_states": unknown, "is_live": live["is_live"] and not unknown}


def compute_query_coverage_subgraph(g: nx.DiGraph, seed_nodes: Sequence[str], top_k: int = 6, min_witness_depth: int = 1) -> Dict[str, Any]:
    """PageRank + Steiner Tree coverage with Bādha vetoes, Sāmśaya/Vikalpa flags, and witness depth."""
    present = [n for n in seed_nodes if n in g]
    if not present:
        return {"is_unified": False, "coverage_ratio": 0.0, "steiner_nodes": [], "pagerank_top": [], "badha_vetoes": [], "shallow_edges": [], "meets_depth": False, "is_complete": False}
    pos_g = nx.DiGraph()
    pos_g.add_nodes_from(g.nodes(data=True))
    badha, shallow, samsaya, vikalpa = [], [], [], []
    for u, v, d in g.edges(data=True):
        w_cnt = int(d.get("witness_count", 1))
        if d.get("memory_tier") == "SAMSAYA": samsaya.append((u, v, str(d.get("role", "ANUPALABDHI"))))
        if d.get("memory_tier") == "VIKALPA": vikalpa.append((u, v, str(d.get("role", "VIKALPA"))))
        if d.get("polarity") == "INHIBITORY" or float(d.get("salience", 1.0)) < 0:
            badha.append((u, v, w_cnt)); continue
        if w_cnt < min_witness_depth: shallow.append((u, v, w_cnt))
        pos_g.add_edge(u, v, **d)
    ug = pos_g.to_undirected()
    pr = nx.algorithms.link_analysis.pagerank_alg._pagerank_python(ug, alpha=0.85, personalization={n: (1.0 / len(present) if n in present else 0.0) for n in ug.nodes()})
    ranked = [n for n, _ in sorted(pr.items(), key=lambda kv: kv[1], reverse=True)[:top_k]]
    comp = nx.node_connected_component(ug, present[0])
    reachable = [n for n in present if n in comp]
    terminals = list(dict.fromkeys([*reachable, *[n for n in ranked if n in comp]]))
    steiner = nx.algorithms.approximation.steiner_tree(ug.subgraph(comp), terminals) if len(terminals) >= 2 else ug.subgraph(terminals)
    unified = len(reachable) == len(seed_nodes)
    return {
        "is_unified": unified, "coverage_ratio": round(len(reachable) / len(seed_nodes), 4),
        "steiner_nodes": list(steiner.nodes()), "pagerank_top": [(n, round(pr[n], 4)) for n in ranked],
        "badha_vetoes": badha, "shallow_edges": shallow, "meets_depth": not shallow,
        "samsaya_edges": samsaya, "vikalpa_edges": vikalpa,
        "is_complete": unified and not shallow and not samsaya and not vikalpa and not badha,
    }


def evaluate_pratipaksa(g: nx.DiGraph, candidate_node_id: str) -> Dict[str, Any]:
    """Pratipakṣa stress-test on inhibitory or ungrounded counter-claims targeting a candidate."""
    counters = [(u, d.get("memory_tier", "PRAMA"), d.get("polarity", "POSITIVE")) for u, v, d in g.edges(data=True) if v == candidate_node_id and (d.get("polarity") == "INHIBITORY" or d.get("memory_tier") in ("SAMSAYA", "VIKALPA"))]
    return {"candidate_id": candidate_node_id, "counter_claims": counters, "counter_claim_count": len(counters), "passes_tarka": not counters}
