import React, { useEffect, useState } from "react";
import { apiFetch } from "../api";

export default function DravyagunaTab() {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  // Evaluator form state
  const [evalName, setEvalName] = useState("Custom Dravya");
  const [rasas, setRasas] = useState("Tikta, Kashaya");
  const [gunas, setGunas] = useState("Laghu, Ruksha");
  const [virya, setVirya] = useState("Ushna");
  const [vipaka, setVipaka] = useState("Katu");
  const [evalResult, setEvalResult] = useState(null);
  const [evalLoading, setEvalLoading] = useState(false);

  useEffect(() => {
    let active = true;
    setLoading(true);
    apiFetch("/api/dravyaguna/list")
      .then((data) => {
        if (active) setItems(data.items || []);
      })
      .catch((err) => {
        if (active) setError(err.message || "Failed to load Dravyaguna items");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  async function handleEvaluate(e) {
    e.preventDefault();
    setEvalLoading(true);
    setError("");
    try {
      const payload = {
        name: evalName.trim() || "Custom Dravya",
        rasas: rasas
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        gunas: gunas
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        virya: virya.trim(),
        vipaka: vipaka.trim(),
      };
      const score = await apiFetch("/api/dravyaguna/evaluate", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      setEvalResult(score);
    } catch (err) {
      setError(err.message || "Evaluation failed");
    } finally {
      setEvalLoading(false);
    }
  }

  function renderDoshaBadges(score) {
    if (!score || !score.net_scores) return null;
    return Object.entries(score.net_scores).map(([dosha, val]) => {
      const effect = score.net_effect?.[dosha] || "";
      return (
        <span key={dosha} className="badge badge-neutral">
          {dosha}: {val > 0 ? `+${val}` : val} {effect ? `(${effect})` : ""}
        </span>
      );
    });
  }

  return (
    <section aria-label="Dravyaguna and Formulations">
      <h2>Dravyaguna &amp; Formulations</h2>

      {error && (
        <div className="alert alert-error" role="alert">
          {error}
        </div>
      )}

      <div className="card">
        <h3>Interactive RGVV Evaluator</h3>
        <form onSubmit={handleEvaluate}>
          <div className="form-row">
            <div className="form-field">
              <label htmlFor="rgvv-name">Dravya / Yoga Name</label>
              <input
                id="rgvv-name"
                type="text"
                value={evalName}
                onChange={(e) => setEvalName(e.target.value)}
              />
            </div>
            <div className="form-field">
              <label htmlFor="rgvv-rasas">Rasas (comma-separated)</label>
              <input
                id="rgvv-rasas"
                type="text"
                value={rasas}
                onChange={(e) => setRasas(e.target.value)}
                placeholder="Madhura, Tikta, Kashaya"
              />
            </div>
            <div className="form-field">
              <label htmlFor="rgvv-gunas">Gunas (comma-separated)</label>
              <input
                id="rgvv-gunas"
                type="text"
                value={gunas}
                onChange={(e) => setGunas(e.target.value)}
                placeholder="Laghu, Snigdha"
              />
            </div>
            <div className="form-field">
              <label htmlFor="rgvv-virya">Virya</label>
              <select
                id="rgvv-virya"
                value={virya}
                onChange={(e) => setVirya(e.target.value)}
              >
                <option value="Ushna">Ushna</option>
                <option value="Shita">Shita</option>
              </select>
            </div>
            <div className="form-field">
              <label htmlFor="rgvv-vipaka">Vipaka</label>
              <select
                id="rgvv-vipaka"
                value={vipaka}
                onChange={(e) => setVipaka(e.target.value)}
              >
                <option value="Madhura">Madhura</option>
                <option value="Amla">Amla</option>
                <option value="Katu">Katu</option>
              </select>
            </div>
          </div>
          <button type="submit" className="btn btn-primary" disabled={evalLoading}>
            {evalLoading ? "Evaluating..." : "Evaluate RGVV"}
          </button>
        </form>

        {evalResult && (
          <div
            style={{
              marginTop: "0.9rem",
              paddingTop: "0.75rem",
              borderTop: "1px solid var(--border)",
            }}
          >
            <p style={{ marginBottom: "0.35rem" }}>
              <strong>{evalResult.name}</strong> — Thermal:{" "}
              <strong>{evalResult.thermal_potency || "N/A"}</strong>, Vipaka:{" "}
              <strong>{evalResult.post_digestive_effect || "N/A"}</strong>{" "}
              {evalResult.tridosha_balancing && (
                <span className="badge badge-safe">Tridosha Balancing</span>
              )}
            </p>
            <div className="tag-row">{renderDoshaBadges(evalResult)}</div>
          </div>
        )}
      </div>

      <div className="card">
        <h3>Dravya &amp; Yoga Materia Medica ({items.length})</h3>
        {loading ? (
          <p className="muted">Loading Dravyaguna catalog...</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Name / Type</th>
                  <th>RGVV Matrix</th>
                  <th>Dosha-Karma</th>
                  <th>Phytochemicals &amp; Cross-Refs</th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <strong>{item.name || item.id}</strong>
                      <br />
                      <span className="badge badge-neutral">{item.type}</span>{" "}
                      {item.score?.tridosha_balancing && (
                        <span className="badge badge-safe">Tridosha</span>
                      )}
                      {item.botanical_name && (
                        <div className="muted">
                          <em>{item.botanical_name}</em>
                        </div>
                      )}
                    </td>
                    <td>
                      <div>
                        <strong>Rasa:</strong>{" "}
                        {(item.rasas || []).join(", ") || "—"}
                      </div>
                      <div>
                        <strong>Guna:</strong>{" "}
                        {(item.gunas || []).join(", ") || "—"}
                      </div>
                      <div>
                        <strong>Virya:</strong> {item.virya || "—"} |{" "}
                        <strong>Vipaka:</strong> {item.vipaka || "—"}
                      </div>
                    </td>
                    <td>
                      <div className="tag-row">{renderDoshaBadges(item.score)}</div>
                    </td>
                    <td>
                      {(item.phytochemicals || []).length > 0 && (
                        <div>
                          <strong>Phytochemicals:</strong>{" "}
                          {item.phytochemicals.join(", ")}
                        </div>
                      )}
                      {(item.mesh_ids || []).length > 0 && (
                        <div className="mono muted">
                          MeSH: {item.mesh_ids.join(", ")}
                        </div>
                      )}
                      {(item.doid_ids || []).length > 0 && (
                        <div className="mono muted">
                          DOID: {item.doid_ids.join(", ")}
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
                {items.length === 0 && (
                  <tr>
                    <td colSpan={4} className="muted">
                      No Dravyas or Yogas found in the Knowledge Graph.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  );
}
