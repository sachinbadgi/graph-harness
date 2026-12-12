"""Temporal (G_when) baseline DAG builder and zero-copy subgraph slicer."""

from typing import Any, Dict, List, Optional, Set, Tuple
import networkx as nx

from symphony_svts.graph import build_kg

WHEN_TYPES: Set[str] = {"Epoch", "Baseline", "Cutover", "EffectiveWindow"}
WHEN_RELATIONS: Set[str] = {"PRECEDES", "SUPERSEDES", "MERGES_INTO", "EFFECTIVE_AT"}


def build_when_kg(nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]]) -> nx.DiGraph:
    """Builds G_when DAG via graph.build_kg() and rejects temporal cycles."""
    when_nodes = [n for n in nodes if n.get("type") in WHEN_TYPES]
    when_ids = {n["id"] for n in when_nodes}
    when_edges = [e for e in edges if e.get("source") in when_ids and e.get("target") in when_ids]
    return build_kg(when_nodes, when_edges, allow_cycles=False)


def slice_for_epoch(
    g_what: nx.DiGraph,
    g_how: nx.DiGraph,
    epoch_id: Optional[str] = None,
    g_when: Optional[nx.DiGraph] = None,
) -> Tuple[nx.DiGraph, nx.DiGraph]:
    """Returns zero-copy (G_what(t), G_how(t)) views for epoch_id (fast-path if None)."""
    if not epoch_id:
        return g_what, g_how
    active: Set[str] = {epoch_id}
    if g_when is not None and epoch_id in g_when:
        active |= {
            u for u in nx.ancestors(g_when, epoch_id)
            if any(g_when.get_edge_data(u, v, {}).get("relation") == "SUPERSEDES" for v in g_when.successors(u))
        }

    def _keep(g: nx.DiGraph):
        def _pred(n: str) -> bool:
            wid = g.nodes[n].get("when_id")
            win = g.nodes[n].get("effective_window")
            return (wid is None and win is None) or wid in active or (isinstance(win, (list, tuple, set)) and epoch_id in win)
        return _pred

    return nx.subgraph_view(g_what, filter_node=_keep(g_what)), nx.subgraph_view(g_how, filter_node=_keep(g_how))
