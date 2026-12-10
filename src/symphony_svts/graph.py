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
