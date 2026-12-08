import React, { useState } from "react";
import { apiFetch } from "../api";

const PRAKRITI_OPTIONS = [
  "Vata",
  "Pitta",
  "Kapha",
  "Vata-Pitta",
  "Pitta-Kapha",
  "Vata-Kapha",
  "Tridosha",
];

function badgeClassForStatus(status) {
  const s = String(status || "").toUpperCase();
  if (s === "SAFE") return "badge badge-safe";
  if (s === "CAUTION") return "badge badge-caution";
  if (s === "CONTRAINDICATED") return "badge badge-contraindicated";
  return "badge badge-neutral";
}

export default function ChikitsaAdvisorTab() {
  const [prakriti, setPrakriti] = useState("Vata-Pitta");
  const [aggravatedDoshas, setAggravatedDoshas] = useState("Vata");
  const [lakshanas, setLakshanas] = useState("Insomnia, Anxiety, Fatigue");
  const [candidateDravya, setCandidateDravya] = useState("Ashwagandha");
  const [anupana, setAnupana] = useState("Warm Milk");
  const [patientConditions, setPatientConditions] = useState("");
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function handleSubmit(e) {
    e.preventDefault();
    setLoading(true);
    setError("");
    try {
      const payload = {
        prakriti,
        aggravated_doshas: aggravatedDoshas
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        lakshanas: lakshanas
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        candidate_dravya: candidateDravya.trim(),
        anupana: anupana.trim(),
        patient_conditions: patientConditions
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
      };
      const data = await apiFetch("/api/chikitsa/advise", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      setResult(data);
    } catch (err) {
      setError(err.message || "Failed to evaluate clinical case");
    } finally {
      setLoading(false);
    }
  }

  const advisory = result?.advisory;
  const gate = result?.convergence_gate;
  const chainSteps = advisory?.chain?.length
    ? advisory.chain
    : gate?.chain || [];

  return (
    <section aria-label="Nidana-Chikitsa Advisor">
      <h2>Nidana–Chikitsa Advisor</h2>

      {error && (
        <div className="alert alert-error" role="alert">
          {error}
        </div>
      )}

      <div className="card">
        <h3>Clinical Case Evaluation</h3>
        <form onSubmit={handleSubmit}>
          <div className="form-row">
            <div className="form-field">
              <label htmlFor="chikitsa-prakriti">Prakriti</label>
              <select
                id="chikitsa-prakriti"
                value={prakriti}
                onChange={(e) => setPrakriti(e.target.value)}
              >
                {PRAKRITI_OPTIONS.map((p) => (
                  <option key={p} value={p}>
                    {p}
                  </option>
                ))}
              </select>
            </div>
            <div className="form-field">
              <label htmlFor="chikitsa-doshas">
                Aggravated Doshas (comma-separated)
              </label>
              <input
                id="chikitsa-doshas"
                type="text"
                value={aggravatedDoshas}
                onChange={(e) => setAggravatedDoshas(e.target.value)}
                placeholder="Vata, Pitta"
              />
            </div>
            <div className="form-field">
              <label htmlFor="chikitsa-lakshanas">
                Lakshanas (comma-separated)
              </label>
              <input
                id="chikitsa-lakshanas"
                type="text"
                value={lakshanas}
                onChange={(e) => setLakshanas(e.target.value)}
                placeholder="Jvara, Daha"
              />
            </div>
          </div>

          <div className="form-row">
            <div className="form-field">
              <label htmlFor="chikitsa-dravya">Candidate Dravya</label>
              <input
                id="chikitsa-dravya"
                type="text"
                value={candidateDravya}
                onChange={(e) => setCandidateDravya(e.target.value)}
                placeholder="Ashwagandha, Guduchi, Brahmi..."
              />
            </div>
            <div className="form-field">
              <label htmlFor="chikitsa-anupana">Anupana (Vehicle)</label>
              <input
                id="chikitsa-anupana"
                type="text"
                value={anupana}
                onChange={(e) => setAnupana(e.target.value)}
                placeholder="Warm Water, Honey, Ghee..."
              />
            </div>
            <div className="form-field">
              <label htmlFor="chikitsa-conditions">
                Patient Conditions (comma-separated)
              </label>
              <input
                id="chikitsa-conditions"
                type="text"
                value={patientConditions}
                onChange={(e) => setPatientConditions(e.target.value)}
                placeholder="pregnancy, ulcer, hypertension..."
              />
            </div>
          </div>

          <button type="submit" className="btn btn-primary" disabled={loading}>
            {loading ? "Evaluating..." : "Evaluate Chikitsa"}
          </button>
        </form>
      </div>

      {advisory && (
        <div className="grid-2">
          <div className="card">
            <h3>Advisory &amp; Safety Verdict</h3>
            <p style={{ display: "flex", alignItems: "center", gap: "0.6rem" }}>
              <strong>Candidate:</strong> {advisory.candidate_dravya}
              <span
                className={badgeClassForStatus(advisory.contraindication)}
                data-testid="chikitsa-status-badge"
              >
                {advisory.contraindication}
              </span>
            </p>
            <p>
              <strong>Recommended Anupana:</strong>{" "}
              {advisory.recommended_anupana || "None specified"}
            </p>
            <p>
              <strong>Prakriti Compatible:</strong>{" "}
              {advisory.prakriti_compatible ? "Yes" : "No"}
            </p>
            {advisory.reasoning && (
              <p className="muted">{advisory.reasoning}</p>
            )}
            {(advisory.warnings || []).length > 0 && (
              <div>
                <strong>Warnings:</strong>
                <ul>
                  {advisory.warnings.map((w, i) => (
                    <li key={i}>{w}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>

          <div className="card">
            <h3>2i Convergence Gate &amp; Samprapti Chain</h3>
            {gate && (
              <div style={{ marginBottom: "0.75rem" }}>
                <div className="tag-row">
                  <span
                    className={
                      gate.is_satisfied ? "badge badge-safe" : "badge badge-caution"
                    }
                  >
                    2i Gate: {gate.is_satisfied ? "SATISFIED" : "UNSATISFIED"}
                  </span>
                  <span
                    className={
                      gate.is_safe ? "badge badge-safe" : "badge badge-contraindicated"
                    }
                  >
                    Safety: {gate.is_safe ? "SAFE" : "UNSAFE"}
                  </span>
                  {gate.tridosha_balancing && (
                    <span className="badge badge-safe">Tridosha Balancing</span>
                  )}
                </div>
              </div>
            )}

            <div>
              <strong>Nidana → Samprapti → Lakshana → Roga → Dravya → Anupana</strong>
              <div className="chain-list" aria-label="Chikitsa reasoning chain">
                {chainSteps.map((step, idx, arr) => (
                  <React.Fragment key={`${step}-${idx}`}>
                    <span className="chain-step">{step}</span>
                    {idx < arr.length - 1 && (
                      <span className="chain-arrow" aria-hidden="true">
                        →
                      </span>
                    )}
                  </React.Fragment>
                ))}
                {chainSteps.length === 0 && (
                  <span className="muted">No chain steps returned.</span>
                )}
              </div>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
