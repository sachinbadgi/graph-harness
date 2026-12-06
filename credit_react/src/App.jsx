import React, { useEffect, useState } from "react";

function readRoleCookie() {
  const match = document.cookie.match(/(?:^|;\s*)svts_role=([^;]+)/);
  return match ? decodeURIComponent(match[1]).toUpperCase() : "MAKER";
}

export default function App() {
  const [role, setRole] = useState(readRoleCookie);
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

  const activeAppId =
    lastResult?.application_id ||
    Object.keys(snapshot?.applications || {}).slice(-1)[0] ||
    applicationId;
  const activeApp = snapshot?.applications?.[activeAppId];
  const clm = snapshot?.active_contract;
  const pam = snapshot?.active_pam_contract;
  const gate = snapshot?.convergence_gate;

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
          <span className="role-pill">Active Role: {role}</span>
          <button type="button" onClick={() => switchRole("MAKER")}>
            Switch to Maker
          </button>
          <button type="button" onClick={() => switchRole("CHECKER")}>
            Switch to Checker
          </button>
        </div>
      </header>

      {error && (
        <div className="error-banner" role="alert">
          {error}
        </div>
      )}

      <section className="grid-layout">
        <form className="card" onSubmit={handleApply}>
          <h2>Credit Application &amp; CDM Intake (BIAN)</h2>
          <label htmlFor="app-id">Application ID</label>
          <input id="app-id" type="text" value={applicationId} onChange={(e) => setApplicationId(e.target.value)} />

          <label htmlFor="borrower">Borrower</label>
          <input id="borrower" type="text" value={borrower} onChange={(e) => setBorrower(e.target.value)} />

          <label htmlFor="req-amount">Requested Amount</label>
          <input id="req-amount" type="number" value={requestedAmount} onChange={(e) => setRequestedAmount(e.target.value)} />

          <label htmlFor="asset-id">Asset ID</label>
          <input id="asset-id" type="text" value={assetId} onChange={(e) => setAssetId(e.target.value)} />

          <label htmlFor="asset-class">Asset Class</label>
          <input id="asset-class" type="text" list="asset-classes" value={assetClass} onChange={(e) => setAssetClass(e.target.value)} />
          <datalist id="asset-classes">
            <option value="SOVEREIGN_BOND" />
            <option value="CORPORATE_BOND" />
            <option value="CASH" />
          </datalist>

          <label htmlFor="market-val">Market Value</label>
          <input id="market-val" type="number" value={marketValue} onChange={(e) => setMarketValue(e.target.value)} />

          <label htmlFor="rating">Credit Rating</label>
          <input id="rating" type="text" value={rating} onChange={(e) => setRating(e.target.value)} />

          <label htmlFor="currency">Currency</label>
          <input id="currency" type="text" value={currency} onChange={(e) => setCurrency(e.target.value)} />

          <label htmlFor="maturity-years">Maturity Years</label>
          <input id="maturity-years" type="number" value={maturityYears} onChange={(e) => setMaturityYears(e.target.value)} />

          <label htmlFor="max-ltv">Max LTV Covenant</label>
          <input id="max-ltv" type="number" step="0.01" value={maxLtv} onChange={(e) => setMaxLtv(e.target.value)} />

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
          <h2>ACTUS Contract Engine (CLM &amp; PAM)</h2>
          <label htmlFor="drawn-rate">Drawn Rate</label>
          <input id="drawn-rate" type="number" step="0.001" value={drawnRate} onChange={(e) => setDrawnRate(e.target.value)} />

          <label htmlFor="fee-rate">Commitment Fee Rate</label>
          <input id="fee-rate" type="number" step="0.001" value={commitmentFeeRate} onChange={(e) => setCommitmentFeeRate(e.target.value)} />

          <label htmlFor="days-elapsed">Days Elapsed</label>
          <input id="days-elapsed" type="number" value={daysElapsed} onChange={(e) => setDaysElapsed(e.target.value)} />

          <label htmlFor="new-rate">New Rate</label>
          <input id="new-rate" type="number" step="0.001" value={newRate} onChange={(e) => setNewRate(e.target.value)} />

          <div className="actions">
            <button type="button" onClick={() => postCredit(`/CorporateLoan/CreditFacility/${activeAppId}/Update`, {})}>
              Underwrite
            </button>
            <button
              type="button"
              onClick={() => postCredit(`/CorporateLoan/CreditFacility/${activeAppId}/Control`, { decision: "APPROVE" })}
            >
              Approve
            </button>
            <button
              type="button"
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

          <dl className="state-list">
            <dt>Application / Status</dt>
            <dd>{activeAppId} · {activeApp?.application_status || "NONE"}</dd>
            <dt>Facility / Contract</dt>
            <dd>{snapshot?.facility_status || "INACTIVE"} · {snapshot?.actus_contract_type || "NONE"}</dd>
            <dt>CLM Drawn / Undrawn</dt>
            <dd>{clm ? `$${clm.drawn_balance.toLocaleString()} / $${clm.undrawn_limit.toLocaleString()}` : "$0 / $0"}</dd>
            <dt>CLM Interest / Fee</dt>
            <dd>{clm ? `$${clm.accrued_drawn_interest.toLocaleString()} / $${clm.accrued_commitment_fee.toLocaleString()}` : "$0 / $0"}</dd>
            <dt>PAM Nominal / Accrued</dt>
            <dd>{pam ? `$${pam.nominal_value.toLocaleString()} / $${pam.accrued_interest.toLocaleString()}` : "$0 / $0"}</dd>
            <dt>Performance (PRF)</dt>
            <dd>{clm?.performance || pam?.performance || "PF"}</dd>
          </dl>
        </section>

        <section className="card">
          <h2>FINOS CDM Portfolio &amp; 2i LTV Gate</h2>
          <dl className="state-list">
            <dt>Schedule / Margin</dt>
            <dd>{snapshot?.cdm_schedule_id} · {activeApp?.margin_status || "N/A"}</dd>
            <dt>Gross / Net Collateral</dt>
            <dd>
              ${(activeApp?.gross_market_value || 0).toLocaleString()} / $
              {(activeApp?.net_collateral_value || 0).toLocaleString()}
            </dd>
            <dt>Blended Haircut</dt>
            <dd>{((activeApp?.blended_haircut_percentage || 0) * 100).toFixed(2)}%</dd>
            <dt>2i Current / Max LTV</dt>
            <dd>
              {gate ? `${(gate.current_ltv * 100).toFixed(2)}% / ${(gate.max_ltv_covenant * 100).toFixed(0)}%` : "0% / 75%"}
            </dd>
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
          <h2>BIAN Service Domain Operations</h2>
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
        </section>
      </section>
    </main>
  );
}
