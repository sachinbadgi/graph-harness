import React, { useEffect, useMemo, useState } from "react";
import { apiFetch, downloadExport } from "../api";

const ENTITY_TYPES = [
  "",
  "Dravya",
  "Yoga",
  "Roga",
  "Lakshana",
  "Nidana",
  "Samprapti",
  "Dosha",
  "Anupana",
  "Phytochemical",
  "ProteinTarget",
];

const NODE_COLORS = {
  Dravya: "#1b4d3e",
  Yoga: "#2d6a4f",
  Roga: "#991b1b",
  Lakshana: "#b45309",
  Nidana: "#7c2d12",
  Samprapti: "#6d28d9",
  Dosha: "#0369a1",
  Anupana: "#0f766e",
  Phytochemical: "#4d7c0f",
  ProteinTarget: "#4338ca",
};

function computeRadialLayout(centerId, nodes) {
  const width = 680;
  const height = 380;
  const cx = width / 2;
  const cy = height / 2;
  const positions = {};
  const others = nodes.filter((n) => n.id !== centerId);
  if (centerId) {
    positions[centerId] = { x: cx, y: cy };
  }
  const radius = Math.min(width, height) * 0.36;
  others.forEach((node, idx) => {
    const angle = (2 * Math.PI * idx) / Math.max(others.length, 1) - Math.PI / 2;
    positions[node.id] = {
      x: cx + radius * Math.cos(angle),
      y: cy + radius * Math.sin(angle),
    };
  });
  return { width, height, positions };
}

export default function KgExplorerTab() {
  const [query, setQuery] = useState("");
  const [entityType, setEntityType] = useState("");
  const [results, setResults] = useState([]);
  const [selectedId, setSelectedId] = useState("");
  const [neighborhood, setNeighborhood] = useState({ center: "", nodes: [], edges: [] });
  const [inspectedNode, setInspectedNode] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function runSearch(qVal = query, typeVal = entityType) {
    setLoading(true);
    setError("");
    try {
      const params = new URLSearchParams();
      if (qVal.trim()) params.set("q", qVal.trim());
      if (typeVal) params.set("type", typeVal);
      params.set("limit", "60");
      const data = await apiFetch(`/api/kg/search?${params.toString()}`);
      const list = data.results || [];
      setResults(list);
      if (list.length > 0 && !selectedId) {
        await loadNeighborhood(list[0].id);
      }
    } catch (err) {
      setError(err.message || "Search failed");
    } finally {
      setLoading(false);
    }
  }

  async function loadNeighborhood(nodeId) {
    if (!nodeId) return;
    setSelectedId(nodeId);
    setError("");
    try {
      const params = new URLSearchParams({ id: nodeId, depth: "1" });
      const data = await apiFetch(`/api/kg/neighborhood?${params.toString()}`);
      setNeighborhood(data);
      const centerNode = (data.nodes || []).find((n) => n.id === nodeId) || null;
      setInspectedNode(centerNode);
    } catch (err) {
      setError(err.message || "Failed to load neighborhood");
    }
  }

  useEffect(() => {
    runSearch("", "");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const layout = useMemo(
    () => computeRadialLayout(neighborhood.center, neighborhood.nodes || []),
    [neighborhood]
  );

  async function handleExport(kind) {
    setError("");
    try {
      if (kind === "cypher") {
        await downloadExport("/api/export/cypher", "ayurveda_kg.cypher");
      } else {
        await downloadExport("/api/export/turtle", "ayurveda_kg.ttl");
      }
    } catch (err) {
      setError(err.message || "Export failed");
    }
  }

  return (
    <section aria-label="Knowledge Graph Explorer">
      <h2>Knowledge Graph Explorer</h2>

      <div className="card">
        <form
          className="form-row"
          onSubmit={(e) => {
            e.preventDefault();
            runSearch(query, entityType);
          }}
        >
          <div className="form-field" style={{ marginBottom: 0 }}>
            <label htmlFor="kg-search-input">Search Entities</label>
            <input
              id="kg-search-input"
              type="search"
              placeholder="Search by name, Sanskrit, botanical name, or ID (e.g. Ashwagandha, Jvara)..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
          <div className="form-field" style={{ flex: "0 0 200px", marginBottom: 0 }}>
            <label htmlFor="kg-type-filter">Entity Type</label>
            <select
              id="kg-type-filter"
              value={entityType}
              onChange={(e) => {
                const nextType = e.target.value;
                setEntityType(nextType);
                runSearch(query, nextType);
              }}
            >
              {ENTITY_TYPES.map((t) => (
                <option key={t || "all"} value={t}>
                  {t || "All Types"}
                </option>
              ))}
            </select>
          </div>
          <div style={{ display: "flex", alignItems: "flex-end", gap: "0.5rem" }}>
            <button type="submit" className="btn btn-primary" disabled={loading}>
              {loading ? "Searching..." : "Search"}
            </button>
            <button
              type="button"
              className="btn"
              onClick={() => handleExport("cypher")}
            >
              Export Cypher
            </button>
            <button
              type="button"
              className="btn"
              onClick={() => handleExport("turtle")}
            >
              Export Turtle
            </button>
          </div>
        </form>
      </div>

      {error && (
        <div className="alert alert-error" role="alert">
          {error}
        </div>
      )}

      <div className="grid-sidebar">
        <div className="card">
          <h3>Matching Entities ({results.length})</h3>
          <ul className="entity-list" aria-label="Knowledge graph search results">
            {results.map((item) => (
              <li key={item.id}>
                <button
                  type="button"
                  className={`entity-item ${selectedId === item.id ? "active" : ""}`}
                  onClick={() => loadNeighborhood(item.id)}
                >
                  <span>
                    <strong>{item.name || item.id}</strong>
                    <br />
                    <span className="muted mono">{item.id}</span>
                  </span>
                  <span className="badge badge-neutral">{item.type || "Node"}</span>
                </button>
              </li>
            ))}
            {results.length === 0 && (
              <li className="muted">No matching entities found.</li>
            )}
          </ul>
        </div>

        <div>
          <div className="card">
            <h3>
              Neighborhood Graph{" "}
              {neighborhood.center ? `— ${neighborhood.center}` : ""}
            </h3>
            <svg
              className="svg-graph"
              viewBox={`0 0 ${layout.width} ${layout.height}`}
              role="group"
              aria-label="Interactive Knowledge Graph Neighborhood"
            >
              <defs>
                <marker
                  id="arrow"
                  viewBox="0 0 10 10"
                  refX="22"
                  refY="5"
                  markerWidth="6"
                  markerHeight="6"
                  orient="auto-start-reverse"
                >
                  <path d="M 0 1 L 10 5 L 0 9 z" fill="#7c7365" />
                </marker>
              </defs>
              {(neighborhood.edges || []).map((edge, idx) => {
                const src = layout.positions[edge.source];
                const tgt = layout.positions[edge.target];
                if (!src || !tgt) return null;
                const mx = (src.x + tgt.x) / 2;
                const my = (src.y + tgt.y) / 2;
                return (
                  <g key={`${edge.source}-${edge.relation}-${edge.target}-${idx}`}>
                    <line
                      x1={src.x}
                      y1={src.y}
                      x2={tgt.x}
                      y2={tgt.y}
                      stroke="#b5ab99"
                      strokeWidth="1.5"
                      markerEnd="url(#arrow)"
                    />
                    <text
                      x={mx}
                      y={my - 4}
                      textAnchor="middle"
                      fontSize="9"
                      fill="#525e54"
                    >
                      {edge.relation}
                    </text>
                  </g>
                );
              })}

              {(neighborhood.nodes || []).map((node) => {
                const pos = layout.positions[node.id];
                if (!pos) return null;
                const isCenter = node.id === neighborhood.center;
                const isInspected = inspectedNode?.id === node.id;
                const fill = NODE_COLORS[node.type] || "#334155";
                const handleSelectNode = () => {
                  setInspectedNode(node);
                  if (node.id !== neighborhood.center) {
                    loadNeighborhood(node.id);
                  }
                };
                return (
                  <g
                    key={node.id}
                    transform={`translate(${pos.x}, ${pos.y})`}
                    role="button"
                    tabIndex={0}
                    aria-label={`Inspect ${node.name || node.id}`}
                    style={{ cursor: "pointer" }}
                    onClick={handleSelectNode}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        handleSelectNode();
                      }
                    }}
                  >
                    <circle
                      r={isCenter ? 20 : 15}
                      fill={fill}
                      stroke={isInspected ? "#f59e0b" : "#ffffff"}
                      strokeWidth={isInspected ? 3 : 2}
                    />
                    <text
                      y={isCenter ? 32 : 27}
                      textAnchor="middle"
                      fontSize="10.5"
                      fontWeight={isCenter ? "700" : "600"}
                      fill="#1c241e"
                    >
                      {node.name || node.id}
                    </text>
                  </g>
                );
              })}
            </svg>
          </div>

          <div className="card">
            <h3>Node &amp; Edge Provenance Inspector</h3>
            {inspectedNode ? (
              <div>
                <p>
                  <strong>{inspectedNode.name || inspectedNode.id}</strong>{" "}
                  <span className="badge badge-neutral">{inspectedNode.type}</span>{" "}
                  <span className="mono muted">{inspectedNode.id}</span>
                </p>
                {inspectedNode.botanical_name && (
                  <p className="muted">
                    Botanical Name: <em>{inspectedNode.botanical_name}</em>
                  </p>
                )}
                {inspectedNode.ayur_ref && (
                  <p className="muted">Classical Ref: {inspectedNode.ayur_ref}</p>
                )}
                {Array.isArray(inspectedNode.synonyms) &&
                  inspectedNode.synonyms.length > 0 && (
                    <p className="muted">
                      Synonyms: {inspectedNode.synonyms.join(", ")}
                    </p>
                  )}
                <div className="table-wrap" style={{ marginTop: "0.75rem" }}>
                  <table>
                    <thead>
                      <tr>
                        <th>Source</th>
                        <th>Relation</th>
                        <th>Target</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(neighborhood.edges || []).map((e, i) => (
                        <tr key={`${e.source}-${e.relation}-${e.target}-${i}`}>
                          <td className="mono">{e.source}</td>
                          <td>
                            <span className="badge badge-neutral">{e.relation}</span>
                          </td>
                          <td className="mono">{e.target}</td>
                        </tr>
                      ))}
                      {(neighborhood.edges || []).length === 0 && (
                        <tr>
                          <td colSpan={3} className="muted">
                            No connected edges in this neighborhood.
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            ) : (
              <p className="muted">Select an entity from the list to inspect its graph neighborhood.</p>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
