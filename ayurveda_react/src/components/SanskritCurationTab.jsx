import React, { useEffect, useState } from "react";
import { apiFetch } from "../api";

function tripleBadgeClass(status) {
  const s = String(status || "").toUpperCase();
  if (s === "VERIFIED") return "badge badge-verified";
  if (s === "REJECTED") return "badge badge-rejected";
  return "badge badge-staged";
}

export default function SanskritCurationTab({ user }) {
  const [text, setText] = useState("aśvagandhā vātakaphaharā balyā rasāyanī");
  const [corpus, setCorpus] = useState("charaka");
  const [section, setSection] = useState("sutra");
  const [verse, setVerse] = useState("1.1");
  const [ingestResult, setIngestResult] = useState(null);
  const [ingestLoading, setIngestLoading] = useState(false);

  const [statusFilter, setStatusFilter] = useState("STAGED");
  const [stagedItems, setStagedItems] = useState([]);
  const [queueLoading, setQueueLoading] = useState(false);
  const [rejectReasons, setRejectReasons] = useState({});
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function loadStaged(filterVal = statusFilter) {
    setQueueLoading(true);
    try {
      const params = new URLSearchParams({ status: filterVal });
      const data = await apiFetch(`/api/sanskrit/staged?${params.toString()}`);
      setStagedItems(data.items || []);
    } catch (err) {
      setError(err.message || "Failed to load staged triples");
    } finally {
      setQueueLoading(false);
    }
  }

  useEffect(() => {
    loadStaged(statusFilter);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [statusFilter]);

  async function handleIngest(e) {
    e.preventDefault();
    setIngestLoading(true);
    setError("");
    setNotice("");
    try {
      const data = await apiFetch("/api/sanskrit/ingest", {
        method: "POST",
        body: JSON.stringify({ text, corpus, section, verse }),
      });
      setIngestResult(data);
      setNotice(
        `Ingested verse (${data.tokens?.length || 0} tokens, ${
          data.staged_triples?.length || 0
        } staged triples).`
      );
      await loadStaged(statusFilter);
    } catch (err) {
      setError(err.message || "Sanskrit ingestion failed");
    } finally {
      setIngestLoading(false);
    }
  }

  async function handleModerate(tripleId, action) {
    setError("");
    setNotice("");
    try {
      const reason = rejectReasons[tripleId] || "";
      await apiFetch("/api/sanskrit/approve", {
        method: "POST",
        body: JSON.stringify({ triple_id: tripleId, action, reason }),
      });
      setNotice(`Triple #${tripleId} ${action === "approve" ? "approved" : "rejected"}.`);
      await loadStaged(statusFilter);
    } catch (err) {
      setError(err.message || `Failed to ${action} triple #${tripleId}`);
    }
  }

  const canIngest = user?.role === "Scholar" || user?.role === "Curator";
  const canCurate = user?.role === "Curator";

  return (
    <section aria-label="Sanskrit Ingestion and Provenance Curation">
      <h2>Sanskrit Ingestion &amp; Provenance Curation</h2>

      {error && (
        <div className="alert alert-error" role="alert">
          {error}
        </div>
      )}
      {notice && (
        <div className="alert alert-info" role="status">
          {notice}
        </div>
      )}

      <div className="card">
        <h3>Ingest Sanskrit / IAST Verse</h3>
        {!canIngest && (
          <p className="muted">
            Sign in as <strong>Scholar</strong> or <strong>Curator</strong> to
            ingest verses.
          </p>
        )}
        <form onSubmit={handleIngest}>
          <div className="form-field">
            <label htmlFor="sanskrit-text">Sanskrit / IAST Verse Text</label>
            <textarea
              id="sanskrit-text"
              rows={2}
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder="Enter IAST or Devanagari verse..."
            />
          </div>
          <div className="form-row">
            <div className="form-field">
              <label htmlFor="sanskrit-corpus">Corpus</label>
              <input
                id="sanskrit-corpus"
                type="text"
                value={corpus}
                onChange={(e) => setCorpus(e.target.value)}
              />
            </div>
            <div className="form-field">
              <label htmlFor="sanskrit-section">Section</label>
              <input
                id="sanskrit-section"
                type="text"
                value={section}
                onChange={(e) => setSection(e.target.value)}
              />
            </div>
            <div className="form-field">
              <label htmlFor="sanskrit-verse">Verse</label>
              <input
                id="sanskrit-verse"
                type="text"
                value={verse}
                onChange={(e) => setVerse(e.target.value)}
              />
            </div>
          </div>
          <button type="submit" className="btn btn-primary" disabled={ingestLoading}>
            {ingestLoading ? "Ingesting..." : "Ingest Verse"}
          </button>
        </form>

        {ingestResult && (
          <div
            style={{
              marginTop: "1rem",
              paddingTop: "0.75rem",
              borderTop: "1px solid var(--border)",
            }}
          >
            <p>
              <strong>4-Boundary SLP1:</strong>{" "}
              <code className="mono">{ingestResult.slp1_text}</code>
            </p>
            <p>
              <strong>URI Prefix:</strong>{" "}
              <code className="mono">{ingestResult.uri_prefix}</code>
            </p>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Pada/Idx</th>
                    <th>Surface</th>
                    <th>SLP1</th>
                    <th>Lemma</th>
                    <th>POS</th>
                    <th>Vibhakti</th>
                    <th>Karaka</th>
                  </tr>
                </thead>
                <tbody>
                  {(ingestResult.tokens || []).map((tok, idx) => (
                    <tr key={`${tok.uri}-${idx}`}>
                      <td className="mono">
                        {tok.pada}.{tok.token_idx}
                      </td>
                      <td>{tok.surface}</td>
                      <td className="mono">{tok.slp1}</td>
                      <td className="mono">{tok.lemma}</td>
                      <td>{tok.pos}</td>
                      <td>{tok.vibhakti}</td>
                      <td>{tok.karaka_role}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>

      <div className="card">
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            flexWrap: "wrap",
            gap: "0.5rem",
            marginBottom: "0.75rem",
          }}
        >
          <h3 style={{ marginBottom: 0 }}>
            Staged Triples Queue ({stagedItems.length})
          </h3>
          <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
            <label htmlFor="staged-status-filter" style={{ marginBottom: 0 }}>
              Status:
            </label>
            <select
              id="staged-status-filter"
              style={{ width: "auto" }}
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              <option value="STAGED">STAGED</option>
              <option value="VERIFIED">VERIFIED</option>
              <option value="REJECTED">REJECTED</option>
              <option value="all">All</option>
            </select>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => loadStaged(statusFilter)}
              disabled={queueLoading}
            >
              Refresh
            </button>
          </div>
        </div>

        {!canCurate && (
          <p className="muted">
            Sign in as <strong>Curator</strong> to approve or reject staged triples.
          </p>
        )}

        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>ID</th>
                <th>Triple (Subject → Predicate → Object)</th>
                <th>Epistemic / Provenance</th>
                <th>Status</th>
                <th>Curation Actions</th>
              </tr>
            </thead>
            <tbody>
              {stagedItems.map((item) => (
                <tr key={item.id}>
                  <td className="mono">#{item.id}</td>
                  <td>
                    <span className="mono">{item.subject_id}</span>{" "}
                    <strong>{item.predicate}</strong>{" "}
                    <span className="mono">{item.object_id}</span>
                  </td>
                  <td>
                    <div>
                      <span className="badge badge-neutral">
                        {item.epistemic_type}
                      </span>{" "}
                      <span className="muted">
                        conf: {Number(item.confidence || 0).toFixed(2)}
                      </span>
                    </div>
                    <div className="mono muted">{item.provenance_uri}</div>
                  </td>
                  <td>
                    <span className={tripleBadgeClass(item.status)}>
                      {item.status || "STAGED"}
                    </span>
                    {item.rejection_reason && (
                      <div className="muted">{item.rejection_reason}</div>
                    )}
                  </td>
                  <td>
                    <div style={{ display: "flex", flexWrap: "wrap", gap: "0.35rem" }}>
                      <button
                        type="button"
                        className="btn btn-sm btn-approve"
                        onClick={() => handleModerate(item.id, "approve")}
                        disabled={item.status === "VERIFIED"}
                      >
                        Approve
                      </button>
                      <input
                        type="text"
                        aria-label={`Rejection reason for triple ${item.id}`}
                        placeholder="Reason (optional)"
                        style={{ width: "130px", padding: "0.25rem 0.4rem" }}
                        value={rejectReasons[item.id] || ""}
                        onChange={(e) =>
                          setRejectReasons((prev) => ({
                            ...prev,
                            [item.id]: e.target.value,
                          }))
                        }
                      />
                      <button
                        type="button"
                        className="btn btn-sm btn-reject"
                        onClick={() => handleModerate(item.id, "reject")}
                        disabled={item.status === "REJECTED"}
                      >
                        Reject
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
              {stagedItems.length === 0 && (
                <tr>
                  <td colSpan={5} className="muted">
                    No triples in queue for status "{statusFilter}".
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}
