import React, { useEffect, useState } from "react";

const STAGES = ["PENDING_ACTIVATION", "ACTIVE", "FROZEN", "CLOSED"];
const ELIGIBLE_CLASSES = ["CASH", "SOVEREIGNBOND", "SOVEREIGN_BOND", "CORPORATEBOND", "CORPORATE_BOND", "COMMERCIALREALESTATE", "EQUITY"];
const RATING_ORDER = { AAA: 10, "AA+": 9, AA: 8, "AA-": 7, "A+": 6, A: 5, "A-": 4, "BBB+": 3, BBB: 2, "BBB-": 1, BB: 0, B: -1, CCC: -2, D: -3 };

function getInitialRole() {
  if (typeof document !== "undefined") {
    const match = document.cookie.match(/(?:^|;\s*)svts_role=([^;]+)/);
    if (match && match[1]) {
      return decodeURIComponent(match[1]).toUpperCase();
    }
  }
  return "MAKER";
}

function getCurrentPath() {
  return typeof window !== "undefined" ? window.location.pathname || "/" : "/";
}

function fmtUsd(val) {
  return `$${Number(val || 0).toLocaleString("en-US")}`;
}

export default function App() {
  const [route, setRoute] = useState(getCurrentPath);
  const [detailTab, setDetailTab] = useState("limits");
  const [role, setRole] = useState(getInitialRole);
  const [state, setState] = useState({ facilities: {}, sublimits: {}, collateral_assets: {} });
  const [statusMessage, setStatusMessage] = useState("PENDING_ACTIVATION");
  const [errorMessage, setErrorMessage] = useState("");

  // Intake fields
  const [creditAppId, setCreditAppId] = useState("APP-001");
  const [facilityId, setFacilityId] = useState("FAC-ACT-01");
  const [customerId, setCustomerId] = useState("CUST-ACME");
  const [globalLimit, setGlobalLimit] = useState("15000000");
  const [facilityLimit, setFacilityLimit] = useState("5000000");
  const [currency, setCurrency] = useState("USD");
  const [maxLtv, setMaxLtv] = useState("0.75");

  // Limit fields
  const [subLimitId, setSubLimitId] = useState("SUB-REV-01");
  const [subLimitType, setSubLimitType] = useState("REVOLVING");
  const [subLimitAmount, setSubLimitAmount] = useState("3000000");
  const [drawdownAmount, setDrawdownAmount] = useState("1000000");
  const [repayAmount, setRepayAmount] = useState("1000000");
  const [amendmentId, setAmendmentId] = useState("AMD-UI-01");
  const [newFacilityLimit, setNewFacilityLimit] = useState("6000000");

  // Collateral fields
  const [assetId, setAssetId] = useState("UST-10Y-01");
  const [assetClass, setAssetClass] = useState("SovereignBond");
  const [marketValue, setMarketValue] = useState("7000000");
  const [creditRating, setCreditRating] = useState("AA");

  const refreshState = async () => {
    try {
      const res = await fetch("/api/state", { credentials: "same-origin" });
      if (res.ok) {
        const data = await res.json();
        setState(data);
      }
    } catch {
      // ignore initial fetch error in isolated tests
    }
  };

  useEffect(() => {
    refreshState();
    const onPop = () => setRoute(getCurrentPath());
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  const navigate = (e, path) => {
    e.preventDefault();
    window.history.pushState({}, "", path);
    setRoute(path);
    if (path.startsWith("/facility/")) {
      const parts = path.replace("/facility/", "").split("/");
      if (parts[0]) setFacilityId(parts[0]);
      if (parts[1] === "collateral") setDetailTab("collateral");
      else if (parts[1] === "limits") setDetailTab("limits");
    }
  };

  const switchRole = (nextRole) => {
    setRole(nextRole);
    document.cookie = `svts_role=${nextRole}; path=/`;
  };

  const callApi = async (url, payload, fallbackStatus) => {
    setErrorMessage("");
    const res = await fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "X-Role": role,
      },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) {
      setErrorMessage(data.error || `Request failed (${res.status})`);
      return;
    }
    setStatusMessage(data.status || fallbackStatus || "OK");
    await refreshState();
  };

  const facParts = route.startsWith("/facility/") ? route.replace("/facility/", "").split("/") : [];
  const routeFacilityId = facParts[0] ? facParts[0].trim() : facilityId;
  const activeFacId = routeFacilityId || facilityId;
  const activeTab = facParts[1] === "collateral" ? "collateral" : facParts[1] === "limits" ? "limits" : detailTab;
  const facilitiesList = Object.values(state.facilities || {});
  const activeFac = state.facilities?.[activeFacId];
  const activeAsset = state.collateral_assets?.[assetId];
  const currentStage = activeFac?.status || statusMessage;
  const sublimitsForFac = Object.values(state.sublimits || {}).filter((s) => s.facility_id === activeFacId);
  const assetsList = Object.values(state.collateral_assets || {});

  const utilizationPct =
    activeFac && activeFac.facility_limit > 0
      ? Math.min(100, Math.round((activeFac.drawn_amount / activeFac.facility_limit) * 100))
      : 0;

  const facilityIdErr = !/^[A-Z0-9-]+$/.test(facilityId.trim()) ? "Must match BIAN pattern ^[A-Z0-9-]+$" : "";
  const assetClassErr = !ELIGIBLE_CLASSES.includes(assetClass.replace(/\s+/g, "").toUpperCase())
    ? `Ineligible under FINOS CDM: ${assetClass}`
    : "";
  const ratingRank = RATING_ORDER[creditRating.trim().toUpperCase()] ?? -99;
  const ratingErr = ratingRank < RATING_ORDER.BBB ? "Rating below CDM minimum BBB" : "";

  return (
    <div className="container">
      <div className="header">
        <div>
          <h1>Corporate Facility Management</h1>
          <p className="subtitle">OMG IFML ListAndDetails &bull; BIAN CreditFacility &bull; FINOS CDM Collateral</p>
        </div>
        <div className="role-bar">
          <span className={`role-pill ${role === "CHECKER" ? "checker" : "maker"}`}>
            Active Role: {role}
          </span>
          <button type="button" className="secondary" onClick={() => switchRole("MAKER")}>
            Switch to Maker
          </button>
          <button type="button" className="secondary" onClick={() => switchRole("CHECKER")}>
            Switch to Checker
          </button>
        </div>
      </div>

      <nav className="journey-nav" aria-label="Journey Navigation">
        <a href="/" className={`nav-link ${route === "/" ? "nav-link-active" : ""}`} onClick={(e) => navigate(e, "/")}>
          Portfolio Worklist
        </a>
        <a href="/intake" className={`nav-link ${route === "/intake" ? "nav-link-active" : ""}`} onClick={(e) => navigate(e, "/intake")}>
          New Facility Intake
        </a>
      </nav>

      <div className="banner" role="status">
        Status: {currentStage}
        {activeAsset ? ` | Collateral: ${activeAsset.status}` : ""}
      </div>

      {errorMessage ? (
        <div className="error" role="alert">
          {errorMessage}
        </div>
      ) : null}

      {route === "/" ? (
        <>
          <div className="kpi-grid">
            <div className="kpi-card">
              <span className="kpi-label">Global Customer Limit</span>
              <span className="kpi-value">{fmtUsd(activeFac?.global_limit ?? globalLimit)}</span>
            </div>
            <div className="kpi-card">
              <span className="kpi-label">Facility Limit / Drawn</span>
              <span className="kpi-value">
                {fmtUsd(activeFac?.drawn_amount ?? 0)} / {fmtUsd(activeFac?.facility_limit ?? facilityLimit)}
              </span>
              <div
                className="progress-track"
                role="progressbar"
                aria-label="Facility Utilization"
                aria-valuenow={utilizationPct}
                aria-valuemin={0}
                aria-valuemax={100}
              >
                <div className="progress-fill" style={{ width: `${utilizationPct}%` }} />
              </div>
            </div>
            <div className="kpi-card">
              <span className="kpi-label">Pledged Collateral (CDM Net)</span>
              <span className="kpi-value">{fmtUsd(activeFac?.pledged_collateral_value ?? 0)}</span>
            </div>
            <div className="kpi-card">
              <span className="kpi-label">Current LTV vs Covenant</span>
              <span className="kpi-value">
                {((activeFac?.current_ltv ?? 0) * 100).toFixed(1)}% / {((activeFac?.max_ltv_covenant ?? Number(maxLtv)) * 100).toFixed(0)}%{" "}
                <span className={activeFac?.covenant_status === "BREACH" ? "badge-breach" : "badge-ok"}>
                  ({activeFac?.covenant_status || "OK"})
                </span>
              </span>
            </div>
          </div>

          <div className="card">
            <h2>Facilities Worklist</h2>
            <table className="data-table" aria-label="Facilities">
              <thead>
                <tr>
                  <th>Facility ID</th>
                  <th>Customer</th>
                  <th>Global Limit</th>
                  <th>Facility Limit</th>
                  <th>Drawn</th>
                  <th>Available</th>
                  <th>LTV</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {facilitiesList.map((f) => (
                  <tr key={f.facility_id}>
                    <td>
                      <a href={`/facility/${f.facility_id}`} onClick={(e) => navigate(e, `/facility/${f.facility_id}`)}>
                        {f.facility_id}
                      </a>
                    </td>
                    <td>{f.customer_id}</td>
                    <td>{fmtUsd(f.global_limit)}</td>
                    <td>{fmtUsd(f.facility_limit)}</td>
                    <td>{fmtUsd(f.drawn_amount)}</td>
                    <td>{fmtUsd(f.available_limit)}</td>
                    <td>{(Number(f.current_ltv || 0) * 100).toFixed(1)}%</td>
                    <td>{f.status}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      ) : null}

      {route === "/intake" ? (
        <div className="card">
          <h2>New Facility Intake</h2>
          <div className="field">
            <div className="field-label-row">
              <label htmlFor="f-app-id">Credit Application ID</label>
              <span className="opt-badge">Optional</span>
            </div>
            <input id="f-app-id" value={creditAppId} onChange={(e) => setCreditAppId(e.target.value)} />
          </div>
          <div className="field">
            <div className="field-label-row">
              <label htmlFor="f-fac-id">Facility ID</label>
              <span className="req-badge">* Required</span>
            </div>
            <input id="f-fac-id" required value={facilityId} onChange={(e) => setFacilityId(e.target.value)} />
            {facilityIdErr ? <span className="field-err">{facilityIdErr}</span> : null}
          </div>
          <div className="field">
            <div className="field-label-row">
              <label htmlFor="f-cust-id">Customer ID</label>
              <span className="req-badge">* Required</span>
            </div>
            <input id="f-cust-id" required value={customerId} onChange={(e) => setCustomerId(e.target.value)} />
          </div>
          <div className="field">
            <div className="field-label-row">
              <label htmlFor="f-glb-limit">Global Limit</label>
              <span className="req-badge">* Required</span>
            </div>
            <input id="f-glb-limit" type="number" required value={globalLimit} onChange={(e) => setGlobalLimit(e.target.value)} />
          </div>
          <div className="field">
            <div className="field-label-row">
              <label htmlFor="f-fac-limit">Facility Limit</label>
              <span className="req-badge">* Required</span>
            </div>
            <input id="f-fac-limit" type="number" required value={facilityLimit} onChange={(e) => setFacilityLimit(e.target.value)} />
          </div>
          <div className="field">
            <div className="field-label-row">
              <label htmlFor="f-ccy">Currency</label>
              <span className="req-badge">* Required</span>
            </div>
            <select id="f-ccy" required value={currency} onChange={(e) => setCurrency(e.target.value)}>
              <option value="USD">USD</option>
              <option value="EUR">EUR</option>
              <option value="GBP">GBP</option>
            </select>
          </div>
          <div className="field">
            <div className="field-label-row">
              <label htmlFor="f-ltv">Max LTV Covenant</label>
              <span className="opt-badge">Optional</span>
            </div>
            <input id="f-ltv" type="number" step="0.01" value={maxLtv} onChange={(e) => setMaxLtv(e.target.value)} />
          </div>
          <div className="actions">
            <button
              type="button"
              onClick={() =>
                callApi(
                  "/facilities/handoff",
                  {
                    credit_application_id: creditAppId,
                    facility_id: facilityId,
                    customer_id: customerId,
                    global_limit: Number(globalLimit),
                    facility_limit: Number(facilityLimit),
                    currency,
                    max_ltv_covenant: Number(maxLtv),
                  },
                  "PENDING_ACTIVATION"
                )
              }
            >
              Ingest Handoff
            </button>
            <button
              type="button"
              onClick={() =>
                callApi(
                  "/facilities/create",
                  {
                    facility_id: facilityId,
                    customer_id: customerId,
                    global_limit: Number(globalLimit),
                    facility_limit: Number(facilityLimit),
                    currency,
                    max_ltv_covenant: Number(maxLtv),
                  },
                  "PENDING_ACTIVATION"
                )
              }
            >
              Create Facility
            </button>
          </div>
        </div>
      ) : null}

      {route.startsWith("/facility/") ? (
        <>
          <div className="stepper-bar">
            <strong>Facility Workspace: {activeFacId}</strong>
            <div className="stepper">
              {STAGES.map((st) => (
                <span key={st} className={`step ${currentStage === st ? "step-active" : ""}`}>
                  {st}
                </span>
              ))}
            </div>
          </div>

          <div className="card">
            <h2>Lifecycle &amp; Derived Metrics</h2>
            <div className="readonly-grid">
              <div className="field">
                <div className="field-label-row">
                  <label htmlFor="ro-status">Facility Status</label>
                  <span className="ro-badge">READ-ONLY</span>
                </div>
                <input id="ro-status" readOnly value={currentStage} />
              </div>
              <div className="field">
                <div className="field-label-row">
                  <label htmlFor="ro-drawn">Drawn Amount</label>
                  <span className="ro-badge">READ-ONLY</span>
                </div>
                <input id="ro-drawn" readOnly value={fmtUsd(activeFac?.drawn_amount ?? 0)} />
              </div>
              <div className="field">
                <div className="field-label-row">
                  <label htmlFor="ro-avail">Available Limit</label>
                  <span className="ro-badge">READ-ONLY</span>
                </div>
                <input id="ro-avail" readOnly value={fmtUsd(activeFac?.available_limit ?? facilityLimit)} />
              </div>
              <div className="field">
                <div className="field-label-row">
                  <label htmlFor="ro-cdm">CDM Net Collateral Value</label>
                  <span className="ro-badge">READ-ONLY</span>
                </div>
                <input id="ro-cdm" readOnly value={fmtUsd(activeFac?.pledged_collateral_value ?? 0)} />
              </div>
            </div>
            <div className="actions">
              <button type="button" onClick={() => callApi("/facilities/activate", { facility_id: activeFacId }, "ACTIVE")}>
                Activate Facility
              </button>
              <button type="button" onClick={() => callApi("/facilities/freeze", { facility_id: activeFacId, reason: "Review" }, "FROZEN")}>
                Freeze Facility
              </button>
              <button type="button" onClick={() => callApi("/facilities/unfreeze", { facility_id: activeFacId }, "ACTIVE")}>
                Restore Facility
              </button>
              <button type="button" onClick={() => callApi("/facilities/close", { facility_id: activeFacId }, "CLOSED")}>
                Close Facility
              </button>
            </div>
          </div>

          <div className="actions">
            <button
              type="button"
              className={activeTab === "limits" ? "" : "secondary"}
              onClick={() => {
                setDetailTab("limits");
                window.history.pushState({}, "", `/facility/${activeFacId}/limits`);
                setRoute(`/facility/${activeFacId}/limits`);
              }}
            >
              Limits &amp; Servicing
            </button>
            <button
              type="button"
              className={activeTab === "collateral" ? "" : "secondary"}
              onClick={() => {
                setDetailTab("collateral");
                window.history.pushState({}, "", `/facility/${activeFacId}/collateral`);
                setRoute(`/facility/${activeFacId}/collateral`);
              }}
            >
              Collateral &amp; LTV
            </button>
          </div>

          {activeTab === "limits" ? (
            <div className="card">
              <h2>Limits &amp; Servicing ({activeFacId})</h2>
              <div className="field">
                <div className="field-label-row">
                  <label htmlFor="l-sub-id">Sub-Limit ID</label>
                  <span className="req-badge">* Required</span>
                </div>
                <input id="l-sub-id" required value={subLimitId} onChange={(e) => setSubLimitId(e.target.value)} />
              </div>
              <div className="field">
                <div className="field-label-row">
                  <label htmlFor="l-sub-type">Sub-Limit Type</label>
                  <span className="req-badge">* Required</span>
                </div>
                <select id="l-sub-type" required value={subLimitType} onChange={(e) => setSubLimitType(e.target.value)}>
                  <option value="REVOLVING">REVOLVING</option>
                  <option value="TERM">TERM</option>
                  <option value="LC_GUARANTEE">LC_GUARANTEE</option>
                </select>
              </div>
              <div className="field">
                <div className="field-label-row">
                  <label htmlFor="l-sub-amt">Sub-Limit Amount</label>
                  <span className="req-badge">* Required</span>
                </div>
                <input id="l-sub-amt" type="number" required value={subLimitAmount} onChange={(e) => setSubLimitAmount(e.target.value)} />
              </div>
              <div className="actions">
                <button
                  type="button"
                  onClick={() =>
                    callApi("/limits/sublimit", {
                      facility_id: activeFacId,
                      sublimit_id: subLimitId,
                      sublimit_type: subLimitType,
                      amount: Number(subLimitAmount),
                    })
                  }
                >
                  Allocate Sub-Limit
                </button>
              </div>
              <div className="field">
                <div className="field-label-row">
                  <label htmlFor="l-draw-amt">Drawdown Amount</label>
                  <span className="req-badge">* Required</span>
                </div>
                <input id="l-draw-amt" type="number" required value={drawdownAmount} onChange={(e) => setDrawdownAmount(e.target.value)} />
              </div>
              <div className="actions">
                <button
                  type="button"
                  onClick={() =>
                    callApi("/limits/drawdown", {
                      facility_id: activeFacId,
                      sublimit_id: subLimitId,
                      amount: Number(drawdownAmount),
                    })
                  }
                >
                  Execute Drawdown
                </button>
              </div>
              <div className="field">
                <div className="field-label-row">
                  <label htmlFor="l-rep-amt">Repayment Amount</label>
                  <span className="req-badge">* Required</span>
                </div>
                <input id="l-rep-amt" type="number" required value={repayAmount} onChange={(e) => setRepayAmount(e.target.value)} />
              </div>
              <div className="actions">
                <button
                  type="button"
                  onClick={() =>
                    callApi("/limits/repay", {
                      facility_id: activeFacId,
                      sublimit_id: subLimitId,
                      amount: Number(repayAmount),
                    })
                  }
                >
                  Execute Repayment
                </button>
              </div>

              <div className="field">
                <div className="field-label-row">
                  <label htmlFor="l-amd-id">Amendment ID</label>
                  <span className="req-badge">* Required</span>
                </div>
                <input id="l-amd-id" required value={amendmentId} onChange={(e) => setAmendmentId(e.target.value)} />
              </div>
              <div className="field">
                <div className="field-label-row">
                  <label htmlFor="l-amd-lim">New Facility Limit</label>
                  <span className="req-badge">* Required</span>
                </div>
                <input id="l-amd-lim" type="number" required value={newFacilityLimit} onChange={(e) => setNewFacilityLimit(e.target.value)} />
              </div>
              <div className="actions">
                <button
                  type="button"
                  onClick={() =>
                    callApi("/limits/amend", {
                      facility_id: activeFacId,
                      amendment_id: amendmentId,
                      new_facility_limit: Number(newFacilityLimit),
                    })
                  }
                >
                  Request Limit Amendment
                </button>
                <button
                  type="button"
                  onClick={() =>
                    callApi("/limits/amend/approve", {
                      amendment_id: amendmentId,
                      decision: "APPROVE",
                    })
                  }
                >
                  Approve Limit Amendment
                </button>
              </div>

              <h3>Sub-Limits</h3>
              <table className="data-table" aria-label="Sub-Limits">
                <thead>
                  <tr>
                    <th>Sub-Limit</th>
                    <th>Type</th>
                    <th>Limit</th>
                    <th>Drawn</th>
                  </tr>
                </thead>
                <tbody>
                  {sublimitsForFac.map((s) => (
                    <tr key={s.sublimit_id}>
                      <td>{s.sublimit_id}</td>
                      <td>{s.sublimit_type}</td>
                      <td>{fmtUsd(s.amount)}</td>
                      <td>{fmtUsd(s.drawn_amount)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="card">
              <h2>Collateral &amp; LTV ({activeFacId})</h2>
              <div className="field">
                <div className="field-label-row">
                  <label htmlFor="c-asset-id">Asset ID</label>
                  <span className="req-badge">* Required</span>
                </div>
                <input id="c-asset-id" required value={assetId} onChange={(e) => setAssetId(e.target.value)} />
              </div>
              <div className="field">
                <div className="field-label-row">
                  <label htmlFor="c-asset-cls">Asset Class</label>
                  <span className="req-badge">* Required</span>
                </div>
                <select id="c-asset-cls" required value={assetClass} onChange={(e) => setAssetClass(e.target.value)}>
                  <option value="SovereignBond">SovereignBond</option>
                  <option value="CorporateBond">CorporateBond</option>
                  <option value="Cash">Cash</option>
                  <option value="CommercialRealEstate">CommercialRealEstate</option>
                  <option value="CRYPTO">CRYPTO</option>
                </select>
                {assetClassErr ? <span className="field-err">{assetClassErr}</span> : null}
              </div>
              <div className="field">
                <div className="field-label-row">
                  <label htmlFor="c-mkt-val">Market Value</label>
                  <span className="req-badge">* Required</span>
                </div>
                <input id="c-mkt-val" type="number" required value={marketValue} onChange={(e) => setMarketValue(e.target.value)} />
              </div>
              <div className="field">
                <div className="field-label-row">
                  <label htmlFor="c-rating">Credit Rating</label>
                  <span className="opt-badge">Optional</span>
                </div>
                <select id="c-rating" value={creditRating} onChange={(e) => setCreditRating(e.target.value)}>
                  <option value="AAA">AAA</option>
                  <option value="AA">AA</option>
                  <option value="A">A</option>
                  <option value="BBB">BBB</option>
                  <option value="B">B</option>
                </select>
                {ratingErr ? <span className="field-err">{ratingErr}</span> : null}
              </div>
              <div className="actions">
                <button
                  type="button"
                  onClick={() =>
                    callApi("/collateral/register", {
                      asset_id: assetId,
                      asset_class: assetClass,
                      market_value: Number(marketValue),
                      currency,
                      rating: creditRating,
                    })
                  }
                >
                  Register Collateral
                </button>
                <button
                  type="button"
                  onClick={() =>
                    callApi("/collateral/pledge", {
                      facility_id: activeFacId,
                      asset_id: assetId,
                      pledged_amount: Number(marketValue),
                    })
                  }
                >
                  Pledge Collateral
                </button>
                <button
                  type="button"
                  onClick={() =>
                    callApi("/collateral/revalue", {
                      asset_id: assetId,
                      new_market_value: Number(marketValue),
                    })
                  }
                >
                  Revalue Collateral
                </button>
                <button
                  type="button"
                  onClick={() =>
                    callApi("/collateral/release/request", {
                      facility_id: activeFacId,
                      asset_id: assetId,
                      release_id: "REL-UI-01",
                    })
                  }
                >
                  Request Collateral Release
                </button>
                <button
                  type="button"
                  onClick={() =>
                    callApi("/collateral/release/approve", {
                      release_id: "REL-UI-01",
                      decision: "APPROVE",
                    })
                  }
                >
                  Approve Collateral Release
                </button>
              </div>

              <h3>Collateral Portfolio</h3>
              <table className="data-table" aria-label="Collateral Portfolio">
                <thead>
                  <tr>
                    <th>Asset</th>
                    <th>Class</th>
                    <th>Net (CDM)</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {assetsList.map((a) => (
                    <tr key={a.asset_id}>
                      <td>{a.asset_id}</td>
                      <td>{a.asset_class}</td>
                      <td>{fmtUsd(a.haircut_value)}</td>
                      <td>{a.status}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      ) : null}
    </div>
  );
}
