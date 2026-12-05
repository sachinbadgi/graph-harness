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
  const [drawnRate, setDrawnRate] = useState("0.065");
  const [commitmentFeeRate, setCommitmentFeeRate] = useState("0.005");
  const [daysElapsed, setDaysElapsed] = useState("30");
  const [snapshot, setSnapshot] = useState(null);
  const [lastResult, setLastResult] = useState(null);
  const [error, setError] = useState("");

  async function refreshState() {
    const res = await fetch("/api/state", { credentials: "same-origin" });
    if (res.ok) {
      setSnapshot(await res.json());
    }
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

  async function handleApply(e) {
    e.preventDefault();
    await postCredit("/CorporateLoan/CreditFacility/Initiate", {
      application_id: applicationId,
      borrower,
      requested_amount: Number(requestedAmount),
      asset_id: assetId,
      asset_class: assetClass,
      market_value: Number(marketValue),
      rating,
      currency,
      maturity_years: Number(maturityYears),
    });
  }

  const activeAppId =
    lastResult?.application_id ||
    Object.keys(snapshot?.applications || {}).slice(-1)[0] ||
    applicationId;
  const activeApp = snapshot?.applications?.[activeAppId];
  const clm = snapshot?.active_contract;

  return (
    <main className="credit-shell">
      <header className="credit-header">
        <h1>Corporate Credit Origination</h1>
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
          <h2>Credit Application Intake (BIAN)</h2>
          <label htmlFor="app-id">Application ID</label>
          <input
            id="app-id"
            type="text"
            value={applicationId}
            onChange={(e) => setApplicationId(e.target.value)}
          />

          <label htmlFor="borrower">Borrower</label>
          <input
            id="borrower"
            type="text"
            value={borrower}
            onChange={(e) => setBorrower(e.target.value)}
          />

          <label htmlFor="req-amount">Requested Amount</label>
          <input
            id="req-amount"
            type="number"
            value={requestedAmount}
            onChange={(e) => setRequestedAmount(e.target.value)}
          />

          <label htmlFor="asset-id">Asset ID</label>
          <input
            id="asset-id"
            type="text"
            value={assetId}
            onChange={(e) => setAssetId(e.target.value)}
          />

          <label htmlFor="asset-class">Asset Class</label>
          <input
            id="asset-class"
            type="text"
            list="asset-classes"
            value={assetClass}
            onChange={(e) => setAssetClass(e.target.value)}
          />
          <datalist id="asset-classes">
            <option value="SOVEREIGN_BOND" />
            <option value="CORPORATE_BOND" />
            <option value="CASH" />
          </datalist>

          <label htmlFor="market-val">Market Value</label>
          <input
            id="market-val"
            type="number"
            value={marketValue}
            onChange={(e) => setMarketValue(e.target.value)}
          />

          <label htmlFor="rating">Credit Rating</label>
          <input
            id="rating"
            type="text"
            value={rating}
            onChange={(e) => setRating(e.target.value)}
          />

          <label htmlFor="currency">Currency</label>
          <input
            id="currency"
            type="text"
            value={currency}
            onChange={(e) => setCurrency(e.target.value)}
          />

          <label htmlFor="maturity-years">Maturity Years</label>
          <input
            id="maturity-years"
            type="number"
            value={maturityYears}
            onChange={(e) => setMaturityYears(e.target.value)}
          />

          <button type="submit" className="primary">
            Submit Application
          </button>
        </form>

        <section className="card">
          <h2>Workflow &amp; Domain State (CDM + ACTUS)</h2>
          <label htmlFor="drawn-rate">Drawn Rate</label>
          <input
            id="drawn-rate"
            type="number"
            step="0.001"
            value={drawnRate}
            onChange={(e) => setDrawnRate(e.target.value)}
          />

          <label htmlFor="fee-rate">Commitment Fee Rate</label>
          <input
            id="fee-rate"
            type="number"
            step="0.001"
            value={commitmentFeeRate}
            onChange={(e) => setCommitmentFeeRate(e.target.value)}
          />

          <label htmlFor="days-elapsed">Days Elapsed</label>
          <input
            id="days-elapsed"
            type="number"
            value={daysElapsed}
            onChange={(e) => setDaysElapsed(e.target.value)}
          />

          <div className="actions">
            <button
              type="button"
              onClick={() => postCredit(`/CorporateLoan/CreditFacility/${activeAppId}/Update`, {})}
            >
              Underwrite
            </button>
            <button
              type="button"
              onClick={() =>
                postCredit(`/CorporateLoan/CreditFacility/${activeAppId}/Control`, { decision: "APPROVE" })
              }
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
          </div>

          <dl className="state-list">
            <dt>BIAN Domain</dt>
            <dd>{snapshot?.bian_domain || "CorporateLoan"}</dd>
            <dt>CDM Schedule</dt>
            <dd>{snapshot?.cdm_schedule_id || "NONE"}</dd>
            <dt>Application ID</dt>
            <dd>{activeAppId}</dd>
            <dt>Application Status</dt>
            <dd>{activeApp?.application_status || lastResult?.application_status || "NONE"}</dd>
            <dt>CDM Eligible</dt>
            <dd>{String(activeApp?.cdm_eligible ?? lastResult?.cdm_eligible ?? false)}</dd>
            <dt>Facility Status</dt>
            <dd>{snapshot?.facility_status || "INACTIVE"}</dd>
            <dt>ACTUS Contract</dt>
            <dd>{snapshot?.actus_contract_type || "NONE"}</dd>
            <dt>Drawn Balance</dt>
            <dd>{clm ? `$${clm.drawn_balance.toLocaleString()}` : "$0"}</dd>
            <dt>Undrawn Limit</dt>
            <dd>{clm ? `$${clm.undrawn_limit.toLocaleString()}` : "$0"}</dd>
            <dt>Accrued Interest / Fee</dt>
            <dd>
              {clm
                ? `$${clm.accrued_drawn_interest.toLocaleString()} / $${clm.accrued_commitment_fee.toLocaleString()}`
                : "$0 / $0"}
            </dd>
          </dl>
        </section>
      </section>
    </main>
  );
}
