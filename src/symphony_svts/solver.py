"""Layer 1: Symbolically Verifiable Topology Synthesis (SVTS) Engine."""

from enum import Enum
from itertools import combinations, product
from typing import Any, Dict, List, Optional, Set, Tuple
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
        step_edges: List[Dict[str, Any]] = None,
    ):
        self.topology, self.name, self.path = topology, name, path
        self.edges, self.answer_set = edges, answer_set
        self.step_nodes = step_nodes or []
        self.step_edges = step_edges or []


def is_negative_edge(data: Dict[str, Any]) -> bool:
    """Returns True when an edge represents a security barrier or negative constraint."""
    return bool(data.get("negation") or str(data.get("relation", "")).startswith(("BLOCKED", "DENIED")))


def sample_topologies(g: nx.DiGraph, role_type: str = "Role", max_skeletons: Optional[int] = None) -> List[TopologySkeleton]:
    """Samples all 6 canonical topology patterns, prioritizing PI/RBAC security barriers before max_skeletons truncation."""
    skeletons: List[TopologySkeleton] = []

    def steps(nodes: List[str]) -> List[Dict[str, Any]]:
        return [{"id": n, **g.nodes[n]} for n in nodes]

    def step_edges(nodes: List[str]) -> List[Dict[str, Any]]:
        return [{"source": u, "target": v, **g.get_edge_data(u, v, default={})} for u, v in zip(nodes, nodes[1:])]

    # 1. pi & RBAC 403 security barriers first (never starved by max_skeletons)
    for u, v in g.edges():
        data = g.get_edge_data(u, v, default={})
        if is_negative_edge(data) or "invariant" in data:
            skeletons.append(TopologySkeleton(TopologyPattern.PI, f"pi_{u}_{v}", [u, v], {(u, v)}, {"target": v, "blocked": True, **data}, steps([u, v]), step_edges([u, v])))
    skeletons.extend(synthesize_rbac_barriers(g, role_type=role_type))
    if max_skeletons is not None and len(skeletons) >= max_skeletons:
        return skeletons[:max_skeletons]

    # 2. 1p: Atomic projection
    for u, v in g.edges():
        data = g.get_edge_data(u, v, default={})
        skeletons.append(TopologySkeleton(
            TopologyPattern.ONE_P, f"{u}_{v}", [u, v], {(u, v)},
            {"target": v, **g.nodes[v], **data}, steps([u, v]), step_edges([u, v])
        ))

    # 2. 2p & 3p: Chains via bounded DFS from each node
    def _dfs_chains(path: List[str]) -> None:
        if max_skeletons is not None and len(skeletons) >= max_skeletons:
            return
        if len(path) in (3, 4):
            pat = TopologyPattern.TWO_P if len(path) == 3 else TopologyPattern.THREE_P
            edges = {(path[i], path[i + 1]) for i in range(len(path) - 1)}
            skeletons.append(TopologySkeleton(
                pat, f"{path[0]}_to_{path[-1]}", list(path), edges,
                {"target": path[-1], **g.nodes[path[-1]]}, steps(path), step_edges(path)
            ))
        if len(path) == 4:
            return
        for nbr in g.successors(path[-1]):
            if nbr not in path:
                _dfs_chains(path + [nbr])

    for s in g.nodes():
        _dfs_chains([s])
        if max_skeletons is not None and len(skeletons) >= max_skeletons:
            return skeletons[:max_skeletons]

    # 3. 2i & ip: Convergent intersections
    for target in g.nodes():
        preds = [p for p in g.predecessors(target) if not is_negative_edge(g[p][target])]
        if len(preds) >= 2:
            for p1, p2 in combinations(preds, 2):
                if max_skeletons is not None and len(skeletons) >= max_skeletons:
                    return skeletons[:max_skeletons]
                e2i = {(p1, target), (p2, target)}
                edges_2i = [
                    {"source": p1, "target": target, **g.get_edge_data(p1, target, default={})},
                    {"source": p2, "target": target, **g.get_edge_data(p2, target, default={})},
                ]
                skeletons.append(TopologySkeleton(
                    TopologyPattern.TWO_I, f"intersect_{p1}_{p2}_at_{target}",
                    [p1, p2, target], e2i, {"target": target, **g.nodes[target]},
                    steps([p1, p2, target]), edges_2i
                ))
                for succ in g.successors(target):
                    edges_ip = edges_2i + [{"source": target, "target": succ, **g.get_edge_data(target, succ, default={})}]
                    skeletons.append(TopologySkeleton(
                        TopologyPattern.IP, f"ip_{p1}_{p2}_to_{succ}",
                        [p1, p2, target, succ], e2i | {(target, succ)},
                        {"target": succ, **g.nodes[succ]}, steps([p1, p2, target, succ]), edges_ip
                    ))

    # 5. Extended Role-to-terminal journeys (> 3p)
    for r, t in product([n for n in g if g.nodes[n].get("type") == role_type], [n for n in g if g.nodes[n].get("is_terminal")]):
        for path in nx.all_simple_paths(g, r, t, cutoff=6) if r != t else []:
            if max_skeletons is not None and len(skeletons) >= max_skeletons:
                return skeletons[:max_skeletons]
            if len(path) > 4:
                skeletons.append(TopologySkeleton(TopologyPattern.THREE_P, f"{r}_to_{t}", path, {(path[i], path[i+1]) for i in range(len(path)-1)}, {"target": t, **g.nodes[t]}, steps(path), step_edges(path)))

    return skeletons[:max_skeletons] if max_skeletons is not None else skeletons


def synthesize_rbac_barriers(g: nx.DiGraph, role_type: str = "Role") -> List[TopologySkeleton]:
    """Auto-synthesizes PI 403 barriers for unauthorized Roles on nodes declaring allowed_roles."""
    role_nodes = [(n, g.nodes[n]) for n in g if g.nodes[n].get("type") == role_type]
    barriers: List[TopologySkeleton] = []
    for target, tdata in g.nodes(data=True):
        allowed = tdata.get("allowed_roles")
        if not allowed:
            continue
        allowed_set = {str(r).upper() for r in allowed}
        for r_id, r_data in role_nodes:
            r_name = str(r_data.get("role") or r_id).upper()
            if r_name not in allowed_set and not g.has_edge(r_id, target):
                inv = {"expect_status": 403}
                barriers.append(TopologySkeleton(
                    TopologyPattern.PI, f"rbac_{r_id}_{target}", [r_id, target], {(r_id, target)},
                    {"target": target, "blocked": True, "invariant": inv},
                    [{"id": r_id, **r_data}, {**tdata, "id": target, "expect_status": 403}],
                    [{"source": r_id, "target": target, "relation": "BLOCKED_BY", "invariant": inv}],
                ))
    return barriers


def minimize_tests(g: nx.DiGraph, skeletons: List[TopologySkeleton], role_type: str = "Role") -> List[TopologySkeleton]:
    """SVTS Spec §10: Minimizes test suite via true greedy edge set-cover (deduplicating 1p/PI)."""
    pi_skels = [s for s in skeletons if s.topology == TopologyPattern.PI]
    pi_edges = set().union(*(s.edges for s in pi_skels)) if pi_skels else set()
    uncovered, selected, remaining = set(g.edges()) - pi_edges, list(pi_skels), []
    for skel in skeletons:
        if skel.topology == TopologyPattern.PI:
            continue
        if "invariant" in skel.answer_set and not (skel.edges <= pi_edges):
            selected.append(skel)
            uncovered -= skel.edges
        else:
            remaining.append(skel)
    while uncovered and remaining:
        best = max(remaining, key=lambda s: (len(s.edges & uncovered), 1 if s.step_nodes and s.step_nodes[0].get("type") == role_type else 0))
        gain = best.edges & uncovered
        if not gain:
            break
        selected.append(best)
        uncovered -= gain
        remaining.remove(best)
    return selected


def compute_coverage(g: nx.DiGraph, skeletons: List[TopologySkeleton]) -> Dict[str, Any]:
    """SVTS Spec §8 & §10: Computes coverage metrics across nodes, edges, and topologies."""
    nodes = (set().union(*(set(s.path) for s in skeletons)) & set(g.nodes())) if skeletons else set()
    all_edges = set().union(*(s.edges for s in skeletons)) if skeletons else set()
    edges = all_edges & set(g.edges())
    num_nodes, num_edges = g.number_of_nodes(), g.number_of_edges()
    return {
        "node_coverage": len(nodes) / num_nodes if num_nodes else 1.0,
        "edge_coverage": len(edges) / num_edges if num_edges else 1.0,
        "synthesized_edges": len(all_edges - edges),
        "topologies": sorted(list({s.topology.value for s in skeletons})),
        "count": len(skeletons),
    }


def compute_prime_paths(g: nx.DiGraph, cutoff: int = 8, max_paths: Optional[int] = None) -> List[List[str]]:
    """SVTS Spec v2.4: Computes maximal simple paths using SCC condensation to bound cyclic blowup."""
    cond = nx.condensation(g)
    prime: List[List[str]] = []
    if len(cond) < len(g):
        for s in g.nodes():
            for t in g.nodes():
                if s != t:
                    for p in nx.all_simple_paths(g, s, t, cutoff=cutoff):
                        prime.append(p)
                        if max_paths is not None and len(prime) >= max_paths * 4: break
                if max_paths is not None and len(prime) >= max_paths * 4: break
            if max_paths is not None and len(prime) >= max_paths * 4: break
        for c in nx.simple_cycles(g):
            prime.extend((c[i:] + c[:i] + [c[i]]) for i in range(len(c)))
            if max_paths is not None and len(prime) >= max_paths * 4: break
    else:
        prime = [p for s in g.nodes() for t in g.nodes() if s != t for p in nx.all_simple_paths(g, s, t, cutoff=cutoff)]
    prime.sort(key=len, reverse=True)
    maximal: List[List[str]] = []
    for p in prime:
        if max_paths is not None and len(maximal) >= max_paths: break
        if not any(len(p) < len(m) and any(m[i:i + len(p)] == p for i in range(len(m) - len(p) + 1)) for m in maximal) and p not in maximal:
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


def extract_primary_heading(aria_snapshot: str) -> Optional[str]:
    """Extracts root heading landmark from ARIA snapshot."""
    for line in (aria_snapshot or "").splitlines():
        if line.strip().startswith("- heading "):
            return line.strip()
    return None


def verify_state_observability(
    nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]],
    ui_types: Tuple[str, ...] = ("ViewState", "Screen", "Role", "Actor"),
    api_types: Tuple[str, ...] = ("Endpoint", "ApiEndpointState"),
    epoch_id: Optional[str] = None,
) -> Dict[str, Any]:
    """SVTS Spec v2.4 Chow's FSM Output Law: Enforces non-empty lambda(q, a)."""
    if epoch_id is not None:
        nodes = [n for n in nodes if n.get("when_id") in (None, epoch_id)]
        edges = [e for e in edges if e.get("when_id") in (None, epoch_id)]
    nmap = {n["id"]: {**n.get("properties", {}), **n} for n in nodes}
    ui_edges = [e for e in edges if nmap.get(e.get("source"), {}).get("type") in ui_types]
    silent = []
    for e in ui_edges:
        s_node, t_node = nmap.get(e.get("source"), {}), nmap.get(e.get("target"), {})
        s_snap, t_snap = s_node.get("aria_snapshot", ""), t_node.get("aria_snapshot", "")
        s_h, t_h = extract_primary_heading(s_snap), extract_primary_heading(t_snap)
        is_obs = bool(
            e.get("observable_delta")
            or e.get("invariant")
            or (t_node.get("type") in api_types and bool(t_node.get("endpoint")))
            or (s_h and t_h and s_h != t_h)
            or (s_snap and t_snap and s_snap.strip() != t_snap.strip() and "?" not in str(t_node.get("route", "")))
        )
        if not is_obs:
            silent.append((e.get("source"), e.get("target")))
    obs = len(ui_edges) - len(silent)
    return {
        "total_edges": len(ui_edges),
        "observable_edges": obs,
        "observability_score": obs / len(ui_edges) if ui_edges else 1.0,
        "silent_transitions": silent,
    }


def analyze_multidimensional_health(
    nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]], sod_config: Optional[Dict[str, Any]] = None, cutoff: int = 8
) -> Dict[str, Any]:
    """Multi-perspective health scorecard for UI and Governance."""
    obs = verify_state_observability(nodes, edges)
    g = nx.DiGraph((e["source"], e["target"], e) for e in edges)
    g.add_nodes_from((n["id"], n) for n in nodes)
    sod_kw = sod_config or {}
    sod_ok = all(verify_trajectory_sod(p, g, **sod_kw)["is_sod_compliant"] for r in g if g.in_degree(r) == 0 for s in g if r != s and g.out_degree(s) == 0 for p in nx.all_simple_paths(g, r, s, cutoff=cutoff))
    return {"ui_perspective": {"observability_score": obs["observability_score"], "silent_transitions": obs["silent_transitions"]}, "governance_perspective": {"is_four_eyes_sound": sod_ok}}


def verify_trajectory_sod(
    path: List[str],
    g: Optional[nx.DiGraph] = None,
    maker_role: str = "MAKER",
    checker_role: str = "CHECKER",
    approval_keywords: Tuple[str, ...] = ("Approv", "Disburs"),
) -> Dict[str, Any]:
    """Verifies that an execution trajectory does not bypass Four-Eyes / SoD controls."""
    step_dicts = ([g.nodes[n] for n in path if g and n in g] + [g[u][v] for u, v in zip(path, path[1:]) if g and g.has_edge(u, v)])
    roles = {str(d.get("role") or d.get("actor") or d.get("properties", {}).get("role")).upper() for d in step_dicts if d.get("role") or d.get("actor") or d.get("properties", {}).get("role")}
    has_maker = maker_role.upper() in roles or any(maker_role.capitalize() in n for n in path)
    has_checker = checker_role.upper() in roles or any(checker_role.capitalize() in n for n in path)
    has_approval = any(d.get("is_approval") or d.get("action_type") == "approval" for d in step_dicts) or any(kw in n for n in path for kw in approval_keywords)
    conflict = has_maker and has_approval and not has_checker
    return {"is_sod_compliant": not conflict, "path": path}


def synthesize_mcdc_2i(conditions: List[str]) -> List[Dict[str, Any]]:
    """Synthesizes N+2 MCDC / single-flip truth-table cases for convergent 2i gates."""
    if not conditions:
        return []
    cases: List[Dict[str, Any]] = [
        {**{c: True for c in conditions}, "_expected_pass": True},
        {**{c: False for c in conditions}, "_expected_pass": False},
    ]
    for target in conditions:
        cases.append({**{c: (c != target) for c in conditions}, "_expected_pass": False})
    return cases


def synthesize_pairwise_cases(factors: Dict[str, List[Any]]) -> List[Dict[str, Any]]:
    """Greedy 2-way covering array over multi-factor (Role, State, Action, Boundary) combinations."""
    keys = [k for k, vals in factors.items() if vals]
    if not keys: return []
    uncovered = {(i, a, j, b) for i, j in combinations(range(len(keys)), 2) for a in factors[keys[i]] for b in factors[keys[j]]}
    rows: List[Dict[str, Any]] = []
    while uncovered:
        best_row = max(product(*(factors[k] for k in keys)), key=lambda r: sum(1 for i, j in combinations(range(len(keys)), 2) if (i, r[i], j, r[j]) in uncovered))
        uncovered -= {(i, best_row[i], j, best_row[j]) for i, j in combinations(range(len(keys)), 2)}
        rows.append(dict(zip(keys, best_row)))
    return rows
