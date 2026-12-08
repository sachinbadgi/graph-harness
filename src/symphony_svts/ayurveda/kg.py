"""Persistent Ayurveda Knowledge Graph backed by SQLite and NetworkX."""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import networkx as nx

from symphony_svts.ayurveda.ayurjnanam import AyurvedaOntologyIndex
from symphony_svts.ayurveda.sanskrit import EpistemicType, StagedTriple

_DEFAULT_SEED_PATH = (
    Path(__file__).resolve().parents[3] / "standards" / "ayurveda" / "seed_corpus.json"
)
_TREATMENT_OUT_RELS = ("TREATED_BY_YOGA", "TREATED_BY_DRAVYA")
_TREATMENT_IN_RELS = ("INDICATED_IN",)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _escape_quoted(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r", "\\r")
        .replace("\n", "\\n")
    )


def _cypher_label(raw: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", raw.strip())
    if not cleaned:
        return "Entity"
    return f"L_{cleaned}" if cleaned[0].isdigit() else cleaned


def _turtle_local(node_id: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]", "_", node_id.strip())
    return cleaned or "unknown"


def _turtle_term(raw: str, fallback: str = "Entity") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", raw.strip())
    return cleaned or fallback


class AyurvedaKnowledgeGraph:
    """Deterministic SQLite + NetworkX knowledge graph for Ayurveda entities and triples."""

    def __init__(self, db_path: Union[str, Path] = ":memory:") -> None:
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path)
        self._conn.row_factory = sqlite3.Row
        self.graph: nx.MultiDiGraph = nx.MultiDiGraph()
        self._ontology_index = AyurvedaOntologyIndex([])
        self._init_schema()
        self._hydrate_from_db()

    def __enter__(self) -> "AyurvedaKnowledgeGraph":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        self._conn.close()

    def _init_schema(self) -> None:
        with self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS nodes (
                    id TEXT PRIMARY KEY,
                    type TEXT NOT NULL,
                    name TEXT NOT NULL,
                    properties_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS edges (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source TEXT NOT NULL,
                    relation TEXT NOT NULL,
                    target TEXT NOT NULL,
                    properties_json TEXT NOT NULL,
                    UNIQUE(source, relation, target)
                );
                CREATE TABLE IF NOT EXISTS staged_triples (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    subject_id TEXT NOT NULL,
                    predicate TEXT NOT NULL,
                    object_id TEXT NOT NULL,
                    epistemic_type TEXT NOT NULL,
                    provenance_uri TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    grounded INTEGER NOT NULL,
                    validation_errors_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'STAGED',
                    rejection_reason TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS provenance (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    edge_source TEXT NOT NULL,
                    edge_relation TEXT NOT NULL,
                    edge_target TEXT NOT NULL,
                    provenance_uri TEXT NOT NULL DEFAULT '',
                    epistemic_type TEXT NOT NULL DEFAULT '',
                    confidence REAL NOT NULL DEFAULT 1.0,
                    metadata_json TEXT NOT NULL,
                    recorded_at TEXT NOT NULL
                );
                """
            )

    def _hydrate_from_db(self) -> None:
        self.graph.clear()
        entities: List[Dict[str, Any]] = []
        for row in self._conn.execute(
            "SELECT id, type, name, properties_json FROM nodes ORDER BY id ASC"
        ):
            props = json.loads(row["properties_json"])
            node_data = {**props, "id": row["id"], "type": row["type"], "name": row["name"]}
            self.graph.add_node(row["id"], **node_data)
            entities.append(node_data)

        for row in self._conn.execute(
            "SELECT source, relation, target, properties_json FROM edges ORDER BY id ASC"
        ):
            props = json.loads(row["properties_json"])
            self.graph.add_edge(
                row["source"],
                row["target"],
                key=row["relation"],
                relation=row["relation"],
                **props,
            )

        self._ontology_index = AyurvedaOntologyIndex(entities=entities)

    def _rebuild_ontology_index(self) -> None:
        entities = [
            {"id": nid, **dict(attrs)}
            for nid, attrs in self.graph.nodes(data=True)
            if attrs.get("type") is not None
        ]
        self._ontology_index = AyurvedaOntologyIndex(entities=entities)

    def _record_provenance(
        self,
        source: str,
        relation: str,
        target: str,
        provenance_uri: str,
        epistemic_type: str,
        confidence: float,
        metadata_json: str,
        recorded_at: str,
    ) -> None:
        self._conn.execute(
            """
            INSERT INTO provenance (
                edge_source, edge_relation, edge_target,
                provenance_uri, epistemic_type, confidence,
                metadata_json, recorded_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                source,
                relation,
                target,
                provenance_uri,
                epistemic_type,
                confidence,
                metadata_json,
                recorded_at,
            ),
        )

    def _insert_edge_tx(
        self,
        source: str,
        relation: str,
        target: str,
        provenance: Optional[Dict[str, Any]],
        now: str,
    ) -> bool:
        prov = dict(provenance or {})
        props_json = json.dumps(prov, sort_keys=True)
        cur = self._conn.execute(
            """
            INSERT OR IGNORE INTO edges (source, relation, target, properties_json)
            VALUES (?, ?, ?, ?)
            """,
            (source, relation, target, props_json),
        )
        inserted = cur.rowcount > 0
        if inserted and prov:
            self._record_provenance(
                source=source,
                relation=relation,
                target=target,
                provenance_uri=str(prov.get("provenance_uri", "")),
                epistemic_type=str(prov.get("epistemic_type", "")),
                confidence=float(prov.get("confidence", 1.0)),
                metadata_json=props_json,
                recorded_at=now,
            )
        return inserted

    def bootstrap_seed(
        self, seed_path: Optional[Union[str, Path]] = None
    ) -> Dict[str, int]:
        """Idempotently hydrate the graph from the curated seed corpus JSON."""
        path = Path(seed_path) if seed_path is not None else _DEFAULT_SEED_PATH
        with path.open("r", encoding="utf-8") as fh:
            payload = json.load(fh)

        entities = payload.get("entities", [])
        edges = payload.get("edges", [])
        now = _utc_now()
        nodes_added = 0
        edges_added = 0

        with self._conn:
            for entity in entities:
                node_id = entity["id"]
                node_type = entity.get("type", "Unknown")
                name = entity.get("name", node_id)
                props_json = json.dumps(entity, sort_keys=True)
                cur = self._conn.execute(
                    """
                    INSERT OR IGNORE INTO nodes (id, type, name, properties_json, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (node_id, node_type, name, props_json, now),
                )
                nodes_added += cur.rowcount

            for edge in edges:
                source = edge["source"]
                relation = edge["relation"]
                target = edge["target"]
                extra = {
                    k: v
                    for k, v in edge.items()
                    if k not in ("source", "relation", "target")
                }
                prov_payload = {
                    **extra,
                    "provenance_uri": str(edge.get("provenance_uri", "seed:ayurjnanam")),
                    "epistemic_type": str(edge.get("epistemic_type", "SEED_CORPUS")),
                    "confidence": float(edge.get("confidence", 1.0)),
                }
                if self._insert_edge_tx(source, relation, target, prov_payload, now):
                    edges_added += 1

        self._hydrate_from_db()
        return {
            "nodes_added": nodes_added,
            "edges_added": edges_added,
            "total_nodes": self.graph.number_of_nodes(),
            "total_edges": self.graph.number_of_edges(),
        }

    def add_node(self, node: Dict[str, Any]) -> None:
        """Insert or update a node in SQLite and the in-memory NetworkX graph."""
        if "id" not in node or not str(node["id"]).strip():
            raise ValueError("Node dictionary must include a non-empty 'id'.")
        node_id = str(node["id"])
        node_type = str(node.get("type", "Unknown"))
        name = str(node.get("name", node_id))
        now = _utc_now()
        props_json = json.dumps(node, sort_keys=True)

        with self._conn:
            self._conn.execute(
                """
                INSERT INTO nodes (id, type, name, properties_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    type = excluded.type,
                    name = excluded.name,
                    properties_json = excluded.properties_json
                """,
                (node_id, node_type, name, props_json, now),
            )

        node_data = {**node, "id": node_id, "type": node_type, "name": name}
        self.graph.add_node(node_id, **node_data)
        self._rebuild_ontology_index()

    def add_edge(
        self,
        source: str,
        relation: str,
        target: str,
        provenance: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Insert an edge (and optional provenance record) idempotently."""
        prov = dict(provenance or {})
        now = _utc_now()
        with self._conn:
            inserted = self._insert_edge_tx(source, relation, target, prov, now)

        if inserted:
            self.graph.add_edge(source, target, key=relation, relation=relation, **prov)

    def _node_record(self, node_id: str) -> Dict[str, Any]:
        attrs = dict(self.graph.nodes[node_id]) if node_id in self.graph else {}
        return {"id": node_id, **attrs}

    def search(
        self,
        query: str = "",
        entity_type: Optional[str] = None,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        """Search nodes by ID, name, botanical name, or synonym (via AyurvedaOntologyIndex)."""
        if limit <= 0:
            return []

        type_cf = entity_type.strip().casefold() if entity_type else None

        def _matches_type(record: Dict[str, Any]) -> bool:
            if type_cf is None:
                return True
            return str(record.get("type", "")).casefold() == type_cf

        q = query.strip()
        if not q:
            results: List[Dict[str, Any]] = []
            for nid in sorted(self.graph.nodes):
                rec = self._node_record(nid)
                if _matches_type(rec):
                    results.append(rec)
                    if len(results) >= limit:
                        break
            return results

        seen: set[str] = set()
        results = []

        resolved_id = self._ontology_index.resolve_synonym(q) or self._ontology_index.resolve_ref(q)
        if resolved_id and resolved_id in self.graph:
            rec = self._node_record(resolved_id)
            if _matches_type(rec):
                seen.add(resolved_id)
                results.append(rec)

        q_cf = q.casefold()
        for nid in sorted(self.graph.nodes):
            if len(results) >= limit:
                break
            if nid in seen:
                continue
            rec = self._node_record(nid)
            if not _matches_type(rec):
                continue
            searchable_parts = [
                nid,
                str(rec.get("name", "")),
                str(rec.get("botanical_name", "")),
                str(rec.get("ayur_ref", "")),
            ]
            for syn in rec.get("synonyms") or []:
                searchable_parts.append(str(syn))
            if any(q_cf in part.casefold() for part in searchable_parts if part):
                seen.add(nid)
                results.append(rec)

        return results[:limit]

    def neighborhood(self, node_id: str, depth: int = 1) -> Dict[str, Any]:
        """Return the ego-neighborhood subgraph around node_id up to depth hops."""
        if node_id not in self.graph or depth < 0:
            return {"center": node_id, "nodes": [], "edges": []}

        visited: List[str] = [node_id]
        seen: set[str] = {node_id}
        frontier: List[str] = [node_id]

        for _ in range(depth):
            next_frontier: List[str] = []
            for current in frontier:
                neighbors = list(self.graph.successors(current)) + list(
                    self.graph.predecessors(current)
                )
                for nbr in neighbors:
                    if nbr not in seen:
                        seen.add(nbr)
                        visited.append(nbr)
                        next_frontier.append(nbr)
            frontier = next_frontier
            if not frontier:
                break

        nodes = [self._node_record(nid) for nid in visited]
        edges: List[Dict[str, Any]] = []
        for u, v, key, data in self.graph.edges(keys=True, data=True):
            if u in seen and v in seen:
                rel = data.get("relation", key)
                edges.append({"source": u, "relation": rel, "target": v})

        return {"center": node_id, "nodes": nodes, "edges": edges}

    def stage_triple(self, triple: Union[Dict[str, Any], StagedTriple]) -> int:
        """Stage a candidate triple for human/curator verification."""
        if isinstance(triple, StagedTriple):
            subject_id = triple.subject_id
            predicate = triple.predicate
            object_id = triple.object_id
            epistemic_type = (
                triple.epistemic_type.value
                if isinstance(triple.epistemic_type, EpistemicType)
                else str(triple.epistemic_type)
            )
            provenance_uri = triple.provenance_uri
            confidence = float(triple.confidence)
            grounded = int(bool(triple.grounded))
            validation_errors = list(triple.validation_errors)
        else:
            subject_id = str(triple["subject_id"])
            predicate = str(triple["predicate"])
            object_id = str(triple["object_id"])
            raw_ep = triple.get("epistemic_type", EpistemicType.DOCTRINAL_IDENTITY.value)
            epistemic_type = (
                raw_ep.value if isinstance(raw_ep, EpistemicType) else str(raw_ep)
            )
            provenance_uri = str(triple.get("provenance_uri", ""))
            confidence = float(triple.get("confidence", 1.0))
            grounded = int(bool(triple.get("grounded", True)))
            validation_errors = list(triple.get("validation_errors", []))

        now = _utc_now()
        with self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO staged_triples (
                    subject_id, predicate, object_id, epistemic_type,
                    provenance_uri, confidence, grounded, validation_errors_json,
                    status, rejection_reason, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'STAGED', '', ?, ?)
                """,
                (
                    subject_id,
                    predicate,
                    object_id,
                    epistemic_type,
                    provenance_uri,
                    confidence,
                    grounded,
                    json.dumps(validation_errors),
                    now,
                    now,
                ),
            )
            return int(cur.lastrowid)

    def _get_staged_row(self, triple_id: int) -> sqlite3.Row:
        row = self._conn.execute(
            "SELECT * FROM staged_triples WHERE id = ?", (triple_id,)
        ).fetchone()
        if row is None:
            raise ValueError(f"Staged triple {triple_id} not found.")
        return row

    def _row_to_staged_dict(self, row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "subject_id": row["subject_id"],
            "predicate": row["predicate"],
            "object_id": row["object_id"],
            "epistemic_type": row["epistemic_type"],
            "provenance_uri": row["provenance_uri"],
            "confidence": row["confidence"],
            "grounded": bool(row["grounded"]),
            "validation_errors": json.loads(row["validation_errors_json"]),
            "status": row["status"],
            "rejection_reason": row["rejection_reason"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_staged(self, status: Optional[str] = "STAGED") -> List[Dict[str, Any]]:
        """List staged triples, optionally filtered by status."""
        if status is None:
            rows = self._conn.execute(
                "SELECT * FROM staged_triples ORDER BY id ASC"
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM staged_triples WHERE status = ? ORDER BY id ASC",
                (status,),
            ).fetchall()
        return [self._row_to_staged_dict(r) for r in rows]

    def approve_staged_triple(self, triple_id: int) -> Dict[str, Any]:
        """Approve a staged triple, promoting it into the KG and provenance table atomically."""
        row = self._get_staged_row(triple_id)
        now = _utc_now()
        prov = {
            "provenance_uri": row["provenance_uri"],
            "epistemic_type": row["epistemic_type"],
            "confidence": row["confidence"],
            "staged_triple_id": triple_id,
        }

        with self._conn:
            self._conn.execute(
                "UPDATE staged_triples SET status = 'VERIFIED', updated_at = ? WHERE id = ?",
                (now, triple_id),
            )
            inserted = self._insert_edge_tx(
                source=row["subject_id"],
                relation=row["predicate"],
                target=row["object_id"],
                provenance=prov,
                now=now,
            )

        if inserted:
            self.graph.add_edge(
                row["subject_id"],
                row["object_id"],
                key=row["predicate"],
                relation=row["predicate"],
                **prov,
            )

        return self._row_to_staged_dict(self._get_staged_row(triple_id))

    def reject_staged_triple(self, triple_id: int, reason: str = "") -> Dict[str, Any]:
        """Reject a staged triple with an optional reason."""
        self._get_staged_row(triple_id)
        now = _utc_now()
        with self._conn:
            self._conn.execute(
                """
                UPDATE staged_triples
                SET status = 'REJECTED', rejection_reason = ?, updated_at = ?
                WHERE id = ?
                """,
                (reason, now, triple_id),
            )
        return self._row_to_staged_dict(self._get_staged_row(triple_id))

    def _resolve_target_rogas(
        self, roga_or_lakshana_id: str
    ) -> Tuple[List[str], Optional[str]]:
        node_type = str(self.graph.nodes[roga_or_lakshana_id].get("type", ""))
        if node_type != "Lakshana" and not roga_or_lakshana_id.startswith("lakshana:"):
            return [roga_or_lakshana_id], None

        target_rogas: List[str] = []
        for samp_id, _, data in self.graph.in_edges(roga_or_lakshana_id, data=True):
            if data.get("relation") != "MANIFESTS_LAKSHANA":
                continue
            for _, roga_id, rdata in self.graph.out_edges(samp_id, data=True):
                if rdata.get("relation") == "PROGRESSES_TO_ROGA" and roga_id not in target_rogas:
                    target_rogas.append(roga_id)
        return target_rogas, roga_or_lakshana_id

    def _treatments_for_roga(self, roga_id: str) -> List[str]:
        treatments: List[str] = []
        for _, target_id, data in self.graph.out_edges(roga_id, data=True):
            if data.get("relation") in _TREATMENT_OUT_RELS and target_id not in treatments:
                treatments.append(target_id)
        for source_id, _, data in self.graph.in_edges(roga_id, data=True):
            if data.get("relation") in _TREATMENT_IN_RELS and source_id not in treatments:
                treatments.append(source_id)
        return treatments

    def _expand_samprapti_paths(
        self,
        samp_id: str,
        roga_id: str,
        filter_lakshana: Optional[str],
        treatments: List[str],
    ) -> List[List[str]]:
        nidanas = [
            nid_id
            for nid_id, _, data in self.graph.in_edges(samp_id, data=True)
            if data.get("relation") == "CAUSES_SAMPRAPTI"
        ]
        prefixes = [[nid_id, samp_id] for nid_id in nidanas] or [[samp_id]]

        lakshanas = [
            lak_id
            for _, lak_id, data in self.graph.out_edges(samp_id, data=True)
            if data.get("relation") == "MANIFESTS_LAKSHANA"
            and (filter_lakshana is None or lak_id == filter_lakshana)
        ]

        mid_paths = (
            [prefix + [lak, roga_id] for prefix in prefixes for lak in lakshanas]
            if lakshanas
            else [prefix + [roga_id] for prefix in prefixes]
        )
        if not treatments:
            return mid_paths
        return [mid + [tr] for mid in mid_paths for tr in treatments]

    def nidana_chikitsa_paths(self, roga_or_lakshana_id: str) -> List[List[str]]:
        """Traverse Nidana -> Samprapti -> (Lakshana) -> Roga <- Yoga/Dravya chains."""
        if roga_or_lakshana_id not in self.graph:
            return []

        target_rogas, filter_lakshana = self._resolve_target_rogas(roga_or_lakshana_id)
        paths: List[List[str]] = []

        for roga_id in target_rogas:
            treatments = self._treatments_for_roga(roga_id)
            sampraptis = [
                samp_id
                for samp_id, _, data in self.graph.in_edges(roga_id, data=True)
                if data.get("relation") == "PROGRESSES_TO_ROGA"
            ]
            for samp_id in sampraptis:
                paths.extend(
                    self._expand_samprapti_paths(samp_id, roga_id, filter_lakshana, treatments)
                )
            if not sampraptis:
                paths.extend([roga_id, tr] for tr in treatments)

        return paths

    def stats(self) -> Dict[str, int]:
        """Return node, edge, staged-triple, and provenance counts."""
        staged_counts = {"STAGED": 0, "VERIFIED": 0, "REJECTED": 0}
        for row in self._conn.execute(
            "SELECT status, COUNT(*) AS cnt FROM staged_triples GROUP BY status"
        ):
            staged_counts[row["status"]] = int(row["cnt"])

        prov_count = self._conn.execute("SELECT COUNT(*) FROM provenance").fetchone()[0]
        return {
            "nodes": self.graph.number_of_nodes(),
            "edges": self.graph.number_of_edges(),
            "staged": staged_counts["STAGED"],
            "verified": staged_counts["VERIFIED"],
            "rejected": staged_counts["REJECTED"],
            "provenance": int(prov_count),
        }

    def _sorted_edges(self) -> List[Tuple[str, str, str]]:
        return sorted(
            (
                (u, str(data.get("relation", key)), v)
                for u, v, key, data in self.graph.edges(keys=True, data=True)
            ),
            key=lambda item: (item[0], item[1], item[2]),
        )

    def export_cypher(self) -> str:
        """Export the knowledge graph as Neo4j Cypher MERGE statements."""
        lines: List[str] = []
        for nid in sorted(self.graph.nodes):
            attrs = dict(self.graph.nodes[nid])
            label = _cypher_label(str(attrs.get("type", "Entity")))
            name = _escape_quoted(str(attrs.get("name", nid)))
            lines.append(
                f'MERGE (n:{label} {{id: "{_escape_quoted(nid)}"}}) '
                f'SET n.name = "{name}";'
            )

        for u, rel, v in self._sorted_edges():
            rel_label = _cypher_label(rel)
            lines.append(
                f'MATCH (a {{id: "{_escape_quoted(u)}"}}), '
                f'(b {{id: "{_escape_quoted(v)}"}}) '
                f"MERGE (a)-[:{rel_label}]->(b);"
            )
        return "\n".join(lines)

    def export_turtle(self) -> str:
        """Export the knowledge graph in RDF Turtle (.ttl) format."""
        lines: List[str] = [
            "@prefix ayur: <https://ayurjnanam.org/ontology/> .",
            "@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .",
            "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .",
            "",
        ]
        for nid in sorted(self.graph.nodes):
            attrs = dict(self.graph.nodes[nid])
            subj = f"ayur:{_turtle_local(nid)}"
            ntype = _turtle_term(str(attrs.get("type", "Entity")), fallback="Entity")
            name = _escape_quoted(str(attrs.get("name", nid)))
            lines.append(f'{subj} rdf:type ayur:{ntype} ; rdfs:label "{name}" .')

        for u, rel, v in self._sorted_edges():
            pred = _turtle_term(rel, fallback="RELATED_TO")
            lines.append(f"ayur:{_turtle_local(u)} ayur:{pred} ayur:{_turtle_local(v)} .")

        return "\n".join(lines)

    def export_jsonld(self) -> Dict[str, Any]:
        """Export the knowledge graph as a JSON-LD document."""
        graph_items: List[Dict[str, Any]] = []
        for nid in sorted(self.graph.nodes):
            attrs = dict(self.graph.nodes[nid])
            item: Dict[str, Any] = {
                "@id": nid,
                "@type": f"ayur:{attrs.get('type', 'Entity')}",
                "name": attrs.get("name", nid),
            }
            for k, v in attrs.items():
                if k not in ("id", "type", "name"):
                    item[k] = v

            rels: Dict[str, List[str]] = {}
            for _, target, key, data in self.graph.out_edges(nid, keys=True, data=True):
                rel = str(data.get("relation", key))
                rels.setdefault(rel, []).append(target)
            for rel, targets in sorted(rels.items()):
                item[rel] = sorted(targets)

            graph_items.append(item)

        return {
            "@context": {
                "ayur": "https://ayurjnanam.org/ontology/",
                "name": "http://www.w3.org/2000/01/rdf-schema#label",
            },
            "@graph": graph_items,
        }
