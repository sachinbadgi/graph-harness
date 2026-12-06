import React, { useEffect, useState } from "react";

const STAGES = ["APPLIED", "UNDERWRITTEN", "APPROVED", "ACTIVE"];

function readRoleCookie() {
  const match = document.cookie.match(/(?:^|;\s*)svts_role=([^;]+)/);
  return match ? decodeURIComponent(match[1]).toUpperCase() : "MAKER";
}

function validateFields({ applicationId, requestedAmount, assetClass, rating, currency, snapshot }) {
  const errs = {};
  if (!applicationId.trim()) {
    errs.applicationId = "Application ID is required";
  } else {
    const idRule = snapshot?.bian_field_rules?.application_id;
    if (idRule?.pattern && !new RegExp(idRule.pattern).test(applicationId.trim())) {
      errs.applicationId = `Invalid format (expected ${idRule.pattern})`;
    }
  }
  if (!(Number(requestedAmount) > 0)) errs.requestedAmount = "Must be > 0";
  const classes = snapshot?.cdm_allowed_classes;
  if (classes?.length && !classes.includes(assetClass.trim().toUpperCase())) {
    errs.assetClass = "Ineligible asset class";
  }
  const tiers = snapshot?.cdm_rating_tiers;
  const minRating = snapshot?.cdm_min_credit_rating;
  if (tiers?.length && minRating) {
    const idx = tiers.indexOf(rating.trim().toUpperCase());
    const minIdx = tiers.indexOf(minRating);
    if (idx === -1 || (minIdx !== -1 && idx > minIdx)) {
      errs.rating = `Rating below minimum ${minRating}`;
    }
  }
  const ccys = snapshot?.cdm_allowed_currencies;
  if (ccys?.length && !ccys.includes(currency.trim().toUpperCase())) {
    errs.currency = "Unsupported currency";
  }
  return errs;
}

export default function App() {
  const [role, setRole] = useState(readRoleCookie);
  const [selectedAppId, setSelectedAppId] = useState("");
  const [applicationId, setApplicationId] = useState("APP-001");
  const [borrower, setBorrower] = useState("Acme Corp");
  const [requestedAmount, setRequestedAmount] = useState("5000000");
  const [assetId, setAssetId] = useState("UST-10Y-01");
  const [assetClass, setAssetClass] = useState("SOVEREIGN_BOND");
  const [marketValue, setMarketValue] = useState("7000000");
  const [rating, setRating] = useState("AA");
  const [currency, setCurrency] = useState("USD");
  const [maturityYears, setMaturityYears] = useState("10");
  const [maxLtv, setMaxLtv] = useState("0.75");
  const [drawnRate, setDrawnRate] = useState("0.065");
  const [commitmentFeeRate, setCommitmentFeeRate] = useState("0.005");
  const [daysElapsed, setDaysElapsed] = useState("30");
  const [newRate, setNewRate] = useState("0.072");
  const [snapshot, setSnapshot] = useState(null);
  const [lastResult, setLastResult] = useState(null);
  const [error, setError] = useState("");

  async function refreshState() {
    const res = await fetch("/api/state", { credentials: "same-origin" });
    if (res.ok) setSnapshot(await res.json());
  }

  useEffect(() => {
    refreshState();
  }, []);

  function switchRole(nextRole) {
    document.cookie = `svts_role=${nextRole}; path=/`;
    setRole(nextRole);
  }

  async function postCredit(path, body) {
    setError("");
    const res = await fetch(path, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-Role": role },
      body: JSON.stringify(body),
    });
    const data = await res.json();
    if (!res.ok) {
      setError(data.error || `Request failed (${res.status})`);
    } else {
      setLastResult(data);
      if (data.application_id) setSelectedAppId(data.application_id);
    }
    await refreshState();
  }

  function collateralPayload() {
    return {
      application_id: applicationId,
      borrower,
      requested_amount: Number(requestedAmount),
      max_ltv_covenant: Number(maxLtv),
      asset_id: assetId,
      asset_class: assetClass,
      market_value: Number(marketValue),
      rating,
      currency,
      maturity_years: Number(maturityYears),
    };
  }

  async function handleApply(e) {
    e.preventDefault();
    await postCredit("/CorporateLoan/CreditFacility/Initiate", collateralPayload());
  }

  const appIds = Object.keys(snapshot?.applications || {});
  const activeAppId = selectedAppId || lastResult?.application_id || appIds[0] || applicationId;
  const activeApp = snapshot?.applications?.[activeAppId];
  const currentStatus = activeApp?.application_status || "NONE";
  const stageIndex = STAGES.indexOf(currentStatus);
  const clm = snapshot?.active_contract;
  const pam = snapshot?.active_pam_contract;
  const gate = snapshot?.convergence_gate;
  const fieldErrors = validateFields({ applicationId, requestedAmount, assetClass, rating, currency, snapshot });

  const nextHint =
    currentStatus === "APPLIED"
      ? "Next: Underwrite collateral (Maker)"
      : currentStatus === "UNDERWRITTEN"
      ? role === "CHECKER"
        ? "Next: Approve facility (Checker)"
        : "Switch to Checker to Approve"
      : currentStatus === "APPROVED"
      ? role === "MAKER"
        ? "Next: Activate Facility (Maker)"
        : "Switch to Maker to Activate"
      : currentStatus === "ACTIVE"
      ? "Facility active — Drawdown, Repay, or run PAM events"
      : "Submit a new application to begin";

  return (
    <main className="credit-shell">
      <header className="credit-header">
        <div>
          <h1>Corporate Credit Origination</h1>
          <p className="subtitle">
            BIAN {snapshot?.bian_domain || "CorporateLoan"} v{snapshot?.bian_version || "12.0.0"} ·{" "}
            CDM {snapshot?.cdm_schedule_id || "cdm_eligible_collateral"} · ACTUS CLM + PAM
          </p>
        </div>
        <div className="role-bar">
          <span className={`role-pill ${role === "CHECKER" ? "checker" : "maker"}`}>
            Active Role: {role}
          </span>
          <button type="button" className={role === "MAKER" ? "btn-active" : ""} onClick={() => switchRole("MAKER")}>
            Switch to Maker
          </button>
          <button type="button" className={role === "CHECKER" ? "btn-active" : ""} onClick={() => switchRole("CHECKER")}>
            Switch to Checker
          </button>
        </div>
      </header>

      <section className="stepper-bar" aria-label="Application Lifecycle">
        <div className="app-switcher">
          {appIds.map((id) => (
            <button
              key={id}
              type="button"
              className={`chip ${id === activeAppId ? "chip-active" : ""}`}
              onClick={() => setSelectedAppId(id)}
            >
              {id}
            </button>
          ))}
        </div>
        <ol className="stepper">
          {STAGES.map((st, idx) => (
            <li
              key={st}
              className={`step ${idx < stageIndex ? "done" : ""} ${idx === stageIndex ? "current" : ""}`}
            >
              <span className="step-num">{idx + 1}</span>
              <span>{st}</span>
            </li>
          ))}
        </ol>
        <p className="next-hint">{nextHint}</p>
      </section>

      {error && (
        <div className="error-banner" role="alert">
          {error}
        </div>
      )}

      <section className="kpi-strip">
        <div className="kpi-card">
          <span className="kpi-label">Application / Status</span>
          <strong className="kpi-value">{activeAppId} · {currentStatus}</strong>
        </div>
        <div className="kpi-card">
          <span className="kpi-label">Net CDM Collateral</span>
          <strong className="kpi-value">${(activeApp?.net_collateral_value || 0).toLocaleString()}</strong>
        </div>
        <div className="kpi-card">
          <span className="kpi-label">2i LTV / Max Covenant</span>
          <strong className="kpi-value">
            {gate ? `${(gate.current_ltv * 100).toFixed(1)}% / ${(gate.max_ltv_covenant * 100).toFixed(0)}%` : "0% / 75%"}
          </strong>
        </div>
        <div className="kpi-card">
          <span className="kpi-label">CLM Drawn / Undrawn</span>
          <strong className="kpi-value">
            {clm ? `$${clm.drawn_balance.toLocaleString()} / $${clm.undrawn_limit.toLocaleString()}` : "$0 / $0"}
          </strong>
        </div>
      </section>

      <section className="grid-layout">
        <form className="card" noValidate onSubmit={handleApply}>
          <h2>1. Credit Application &amp; CDM Intake</h2>
          <div className="form-fieldset">
            <h3 className="fieldset-title">Borrower &amp; Facility (BIAN)</h3>
            <div className="form-grid">
              <div className="field">
                <label htmlFor="app-id">Application ID</label>
                <input id="app-id" type="text" value={applicationId} onChange={(e) => setApplicationId(e.target.value)} />
                {fieldErrors.applicationId && <span className="field-error">{fieldErrors.applicationId}</span>}
              </div>
              <div className="field">
                <label htmlFor="borrower">Borrower</label>
                <input id="borrower" type="text" value={borrower} onChange={(e) => setBorrower(e.target.value)} />
              </div>
              <div className="field">
                <label htmlFor="req-amount">Requested Amount</label>
                <div className="input-group">
                  <span className="adorn">$</span>
                  <input id="req-amount" type="number" value={requestedAmount} onChange={(e) => setRequestedAmount(e.target.value)} />
                </div>
                {fieldErrors.requestedAmount && <span className="field-error">{fieldErrors.requestedAmount}</span>}
              </div>
              <div className="field">
                <label htmlFor="max-ltv">Max LTV Covenant</label>
                <span className="hint-inline">{(Number(maxLtv) * 100).toFixed(0)}%</span>
                <input id="max-ltv" type="number" step="0.01" value={maxLtv} onChange={(e) => setMaxLtv(e.target.value)} />
                <input type="range" min="0.25" max="0.95" step="0.05" value={maxLtv} onChange={(e) => setMaxLtv(e.target.value)} aria-label="Max LTV Slider" />
              </div>
            </div>
          </div>

          <div className="form-fieldset">
            <h3 className="fieldset-title">Collateral Asset (FINOS CDM)</h3>
            <div className="form-grid">
              <div className="field">
                <label htmlFor="asset-id">Asset ID</label>
                <input id="asset-id" type="text" value={assetId} onChange={(e) => setAssetId(e.target.value)} />
              </div>
              <div className="field">
                <label htmlFor="asset-class">Asset Class</label>
                <input id="asset-class" type="text" list="asset-classes" value={assetClass} onChange={(e) => setAssetClass(e.target.value)} />
                <datalist id="asset-classes">
                  {(snapshot?.cdm_allowed_classes || ["SOVEREIGN_BOND", "CORPORATE_BOND", "CASH"]).map((c) => (
                    <option key={c} value={c} />
                  ))}
                </datalist>
                <div className="pill-row">
                  {(snapshot?.cdm_allowed_classes || []).map((c) => (
                    <button key={c} type="button" className={`mini-pill ${assetClass === c ? "mini-pill-active" : ""}`} onClick={() => setAssetClass(c)}>{c}</button>
                  ))}
                </div>
                {fieldErrors.assetClass && <span className="field-error">{fieldErrors.assetClass}</span>}
              </div>
              <div className="field">
                <label htmlFor="market-val">Market Value</label>
                <div className="input-group">
                  <span className="adorn">$</span>
                  <input id="market-val" type="number" value={marketValue} onChange={(e) => setMarketValue(e.target.value)} />
                </div>
              </div>
              <div className="field">
                <label htmlFor="rating">Credit Rating</label>
                <span className="hint-inline">min {snapshot?.cdm_min_credit_rating || "BBB"}</span>
                <input id="rating" type="text" value={rating} onChange={(e) => setRating(e.target.value)} />
                <div className="pill-row">
                  {(snapshot?.cdm_rating_tiers || []).slice(0, 5).map((r) => (
                    <button key={r} type="button" className={`mini-pill ${rating === r ? "mini-pill-active" : ""}`} onClick={() => setRating(r)}>{r}</button>
                  ))}
                </div>
                {fieldErrors.rating && <span className="field-error">{fieldErrors.rating}</span>}
              </div>
              <div className="field">
                <label htmlFor="currency">Currency</label>
                <input id="currency" type="text" value={currency} onChange={(e) => setCurrency(e.target.value)} />
                <div className="pill-row">
                  {(snapshot?.cdm_allowed_currencies || []).map((ccy) => (
                    <button key={ccy} type="button" className={`mini-pill ${currency === ccy ? "mini-pill-active" : ""}`} onClick={() => setCurrency(ccy)}>{ccy}</button>
                  ))}
                </div>
                {fieldErrors.currency && <span className="field-error">{fieldErrors.currency}</span>}
              </div>
              <div className="field">
                <label htmlFor="maturity-years">Maturity Years</label>
                <div className="input-group">
                  <input id="maturity-years" type="number" value={maturityYears} onChange={(e) => setMaturityYears(e.target.value)} />
                  <span className="adorn">yrs</span>
                </div>
              </div>
            </div>
          </div>

          <div className="actions">
            <button type="submit" className="primary">
              Submit Application
            </button>
            <button
              type="button"
              onClick={() =>
                postCredit(`/CorporateLoan/CreditFacility/${activeAppId}/Collateral/Pledge`, collateralPayload())
              }
            >
              Pledge Collateral
            </button>
          </div>
        </form>

        <section className="card">
          <h2>2. Workflow &amp; ACTUS Engine</h2>
          <div className="actions primary-workflow">
            <button
              type="button"
              className={currentStatus === "APPLIED" ? "btn-highlight" : ""}
              onClick={() => postCredit(`/CorporateLoan/CreditFacility/${activeAppId}/Update`, {})}
            >
              Underwrite
            </button>
            <button
              type="button"
              className={currentStatus === "UNDERWRITTEN" ? "btn-highlight" : ""}
              onClick={() => postCredit(`/CorporateLoan/CreditFacility/${activeAppId}/Control`, { decision: "APPROVE" })}
            >
              Approve
            </button>
            <button
              type="button"
              className={currentStatus === "APPROVED" ? "btn-highlight" : ""}
              onClick={() =>
                postCredit(`/CorporateLoan/CreditFacility/${activeAppId}/Activate`, {
                  drawn_rate: Number(drawnRate),
                  commitment_fee_rate: Number(commitmentFeeRate),
                })
              }
            >
              Activate Facility
            </button>
            <button
              type="button"
              className={currentStatus === "ACTIVE" ? "btn-highlight" : ""}
              onClick={() =>
                postCredit(`/CorporateLoan/CreditFacility/${activeAppId}/Disbursement/Execute`, { amount: 1000000 })
              }
            >
              Drawdown $1M
            </button>
            <button
              type="button"
              onClick={() =>
                postCredit(`/CorporateLoan/CreditFacility/${activeAppId}/Repayment/Execute`, {
                  amount: 500000,
                  days_elapsed: Number(daysElapsed),
                })
              }
            >
              Accrue &amp; Repay $500K
            </button>
          </div>

          <div className="panel-details">
            <div className="panel-summary">ACTUS CLM &amp; PAM Parameters &amp; Events</div>
            <div className="form-grid">
              <div className="field">
                <label htmlFor="drawn-rate">Drawn Rate</label>
                <input id="drawn-rate" type="number" step="0.001" value={drawnRate} onChange={(e) => setDrawnRate(e.target.value)} />
              </div>
              <div className="field">
                <label htmlFor="fee-rate">Commitment Fee Rate</label>
                <input id="fee-rate" type="number" step="0.001" value={commitmentFeeRate} onChange={(e) => setCommitmentFeeRate(e.target.value)} />
              </div>
              <div className="field">
                <label htmlFor="days-elapsed">Days Elapsed</label>
                <input id="days-elapsed" type="number" value={daysElapsed} onChange={(e) => setDaysElapsed(e.target.value)} />
              </div>
              <div className="field">
                <label htmlFor="new-rate">New Rate</label>
                <input id="new-rate" type="number" step="0.001" value={newRate} onChange={(e) => setNewRate(e.target.value)} />
              </div>
            </div>
            <div className="actions">
              <button
                type="button"
                onClick={() =>
                  postCredit(`/CorporateLoan/CreditFacility/${activeAppId}/PamEvent/Execute`, {
                    event_type: "IP",
                    days_elapsed: Number(daysElapsed),
                  })
                }
              >
                PAM Interest (IP)
              </button>
              <button
                type="button"
                onClick={() =>
                  postCredit(`/CorporateLoan/CreditFacility/${activeAppId}/PamEvent/Execute`, {
                    event_type: "RR",
                    new_rate: Number(newRate),
                  })
                }
              >
                PAM Rate Reset (RR)
              </button>
              <button
                type="button"
                onClick={() =>
                  postCredit(`/CorporateLoan/CreditFacility/${activeAppId}/PamEvent/Execute`, {
                    event_type: "MD",
                    days_elapsed: Number(daysElapsed),
                  })
                }
              >
                PAM Maturity (MD)
              </button>
            </div>
          </div>

          <dl className="state-list">
            <dt>Facility / Contract</dt>
            <dd>{snapshot?.facility_status || "INACTIVE"} · {snapshot?.actus_contract_type || "NONE"}</dd>
            <dt>CLM Interest / Fee</dt>
            <dd>{clm ? `$${clm.accrued_drawn_interest.toLocaleString()} / $${clm.accrued_commitment_fee.toLocaleString()}` : "$0 / $0"}</dd>
            <dt>PAM Nominal / Accrued</dt>
            <dd>{pam ? `$${pam.nominal_value.toLocaleString()} / $${pam.accrued_interest.toLocaleString()}` : "$0 / $0"}</dd>
            <dt>Performance (PRF)</dt>
            <dd>{clm?.performance || pam?.performance || "PF"}</dd>
          </dl>
        </section>

        <section className="card">
          <h2>3. FINOS CDM Portfolio &amp; 2i Gate</h2>
          <dl className="state-list">
            <dt>Schedule / Margin</dt>
            <dd>{snapshot?.cdm_schedule_id} · {activeApp?.margin_status || "N/A"}</dd>
            <dt>Gross / Blended Haircut</dt>
            <dd>${(activeApp?.gross_market_value || 0).toLocaleString()} · {((activeApp?.blended_haircut_percentage || 0) * 100).toFixed(2)}%</dd>
            <dt>Drawdown Permitted</dt>
            <dd>{gate ? String(gate.drawdown_permitted) : "true"}</dd>
            <dt>Collateral Shortfall</dt>
            <dd>${(gate?.collateral_shortfall || 0).toLocaleString()}</dd>
          </dl>
          <table className="mini-table">
            <thead>
              <tr>
                <th>Asset</th>
                <th>Class</th>
                <th>CCY</th>
                <th>Mat</th>
                <th>Haircut</th>
                <th>Value</th>
              </tr>
            </thead>
            <tbody>
              {(activeApp?.portfolio || []).map((a, idx) => (
                <tr key={`${a.asset_id}-${idx}`}>
                  <td>{a.asset_id}</td>
                  <td>{a.asset_class}</td>
                  <td>{a.currency}</td>
                  <td>{a.maturity_years ?? "-"}y</td>
                  <td>{(a.haircut_pct * 100).toFixed(1)}%</td>
                  <td>${a.market_value.toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>

        <section className="card">
          <h2>4. BIAN Service Domain Operations</h2>
          <details open className="panel-details">
            <summary>CorporateLoan Endpoints ({(snapshot?.bian_operations || []).length})</summary>
            <table className="mini-table">
              <thead>
                <tr>
                  <th>Operation</th>
                  <th>CR / BQ</th>
                  <th>Method</th>
                  <th>Path</th>
                </tr>
              </thead>
              <tbody>
                {(snapshot?.bian_operations || []).map((op) => (
                  <tr key={op.operation_id}>
                    <td>{op.operation_id}</td>
                    <td>{op.behavior_qualifier || op.control_record}</td>
                    <td>{op.method}</td>
                    <td><code>{op.path}</code></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </details>
        </section>
      </section>
    </main>
  );
}
