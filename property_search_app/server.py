"""Runnable web server & interactive UI for property_search_app."""

from __future__ import annotations

import dataclasses
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

APP_ROOT = Path(__file__).resolve().parent
if str(APP_ROOT.parent) not in sys.path:
    sys.path.insert(0, str(APP_ROOT.parent))

from property_search_app.backend.controllers.config_controller import ConfigController
from property_search_app.backend.controllers.diligence_controller import DiligenceController
from property_search_app.backend.controllers.risk_audit_controller import RiskAuditController
from property_search_app.backend.controllers.search_controller import SearchController
from property_search_app.backend.controllers.shortlist_controller import ShortlistController
from property_search_app.backend.repositories.parcel_repository import ParcelRepository
from property_search_app.backend.schemas.config_schema import EngineConfig
from property_search_app.backend.schemas.parcel_schema import ParcelCandidate, ParcelSearchQuery

SEARCH_CTRL = SearchController()
DILIGENCE_CTRL = DiligenceController()
RISK_CTRL = RiskAuditController()
CONFIG_CTRL = ConfigController()
SHORTLIST_CTRL = ShortlistController()
PARCEL_REPO = ParcelRepository()
ACTIVE_CFG = EngineConfig()


def _to_jsonable(obj: Any) -> Any:
    if dataclasses.is_dataclass(obj):
        return {k: _to_jsonable(v) for k, v in dataclasses.asdict(obj).items()}
    if isinstance(obj, list):
        return [_to_jsonable(i) for i in obj]
    if isinstance(obj, dict):
        return {k: _to_jsonable(v) for k, v in obj.items()}
    return obj


INDEX_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Pune–Sangli Farmland Search &amp; Diligence Engine</title>
<style>
  :root { --bg:#0f172a; --card:#1e293b; --muted:#94a3b8; --text:#f8fafc; --accent:#22c55e; --warn:#f59e0b; --danger:#ef4444; --border:#334155; }
  * { box-sizing:border-box; }
  body { margin:0; font-family:system-ui,-apple-system,sans-serif; background:var(--bg); color:var(--text); }
  header { padding:16px 24px; border-bottom:1px solid var(--border); display:flex; flex-wrap:wrap; gap:12px; align-items:center; justify-content:space-between; }
  header h1 { margin:0; font-size:18px; }
  .badge { background:#14532d; color:#86efac; padding:4px 10px; border-radius:999px; font-size:12px; }
  .layout { display:grid; grid-template-columns:320px 1fr; gap:16px; padding:20px 24px; max-width:1400px; margin:0 auto; }
  @media (max-width:900px){ .layout { grid-template-columns:1fr; } }
  .panel { background:var(--card); border:1px solid var(--border); border-radius:12px; padding:16px; }
  h2,h3 { margin-top:0; font-size:15px; }
  label { display:block; font-size:12px; color:var(--muted); margin:10px 0 4px; }
  input, select { width:100%; padding:8px 10px; border-radius:8px; border:1px solid var(--border); background:#0f172a; color:var(--text); }
  button { margin-top:12px; padding:9px 14px; border:0; border-radius:8px; background:var(--accent); color:#052e16; font-weight:600; cursor:pointer; }
  button.secondary { background:#334155; color:var(--text); }
  .tabs { display:flex; gap:8px; margin-bottom:14px; flex-wrap:wrap; }
  .tab { padding:7px 12px; border-radius:8px; background:#0f172a; border:1px solid var(--border); color:var(--muted); cursor:pointer; font-size:13px; }
  .tab.active { background:#1e293b; color:var(--text); border-color:var(--accent); }
  .grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(270px,1fr)); gap:12px; }
  .card { background:#0f172a; border:1px solid var(--border); border-radius:10px; padding:12px; }
  .card h4 { margin:0 0 6px; display:flex; justify-content:space-between; }
  .pill { font-size:11px; padding:2px 8px; border-radius:999px; background:#1e293b; color:#cbd5e1; }
  .pill.ok { background:#14532d; color:#86efac; }
  .pill.bad { background:#7f1d1d; color:#fecaca; }
  .alert { padding:10px 12px; border-radius:8px; margin:8px 0; font-size:13px; }
  .alert.danger { background:#450a0a; border:1px solid var(--danger); color:#fecaca; }
  .alert.warn { background:#451a03; border:1px solid var(--warn); color:#fde68a; }
  .alert.ok { background:#052e16; border:1px solid var(--accent); color:#bbf7d0; }
  pre { background:#020617; padding:10px; border-radius:8px; overflow:auto; font-size:12px; }
</style>
</head>
<body>
<header>
  <div>
    <h1>Karaka-KG Farmland Search &amp; Diligence Workbench</h1>
    <div style="font-size:12px;color:var(--muted)">Pune–Sangli NH-48 Corridor • 1–2 Acres Bagayat • ₹50L Cap • Joint Mother Farmer Cert</div>
  </div>
  <div style="display:flex;gap:8px;align-items:center">
    <span class="badge">Karaka-KG + Graph Harness</span>
    <select id="roleSelect" style="width:auto">
      <option value="PRIMARY_BUYER">Role: PRIMARY_BUYER</option>
      <option value="LEGAL_ADVOCATE">Role: LEGAL_ADVOCATE</option>
      <option value="BROKER_PARTNER">Role: BROKER_PARTNER (RBAC Test)</option>
    </select>
  </div>
</header>

<div class="layout">
  <aside class="panel" data-testid="parcel-configurator-form">
    <h2>Buyer Criteria &amp; Configurator</h2>
    <label>Citizenship</label>
    <select id="citizenship">
      <option value="RESIDENT_INDIAN">RESIDENT_INDIAN</option>
      <option value="NRI">NRI (FEMA Gate Test)</option>
    </select>
    <label>Buyer Status</label>
    <select id="buyerStatus">
      <option value="JOINT_WITH_MOTHER_FARMER_CERT">JOINT_WITH_MOTHER_FARMER_CERT</option>
      <option value="NON_AGRICULTURIST">NON_AGRICULTURIST</option>
    </select>
    <label>Max Budget (Lakhs)</label>
    <input id="budgetLakhs" type="number" value="50" />
    <label>Min / Max Acres</label>
    <div style="display:flex;gap:8px">
      <input id="minAcres" type="number" step="0.1" value="1.0" />
      <input id="maxAcres" type="number" step="0.1" value="2.0" />
    </div>
    <label>Max Highway Detour (km)</label>
    <input id="maxDetour" type="number" value="15" />
    <button id="saveCfgBtn">Save Config &amp; Search</button>
    <div id="cfgStatus" style="margin-top:8px;font-size:12px;color:var(--muted)"></div>
    <hr style="border-color:var(--border);margin:16px 0" />
    <h3>Ingest Social Lead (IG / FB)</h3>
    <label>Source Platform &amp; Taluka</label>
    <div style="display:flex;gap:8px">
      <select id="socPlatform"><option value="IG">Instagram</option><option value="FB">Facebook Group/Mkt</option></select>
      <input id="socTaluka" type="text" value="Phaltan" />
    </div>
    <label>Area (Acres) &amp; Price (Lakhs)</label>
    <div style="display:flex;gap:8px">
      <input id="socAcres" type="number" step="0.1" value="1.5" />
      <input id="socLakhs" type="number" step="0.5" value="42" />
    </div>
    <label>Post / Reel / Group URL</label>
    <input id="socUrl" type="url" placeholder="https://www.instagram.com/reel/..." />
    <button id="ingestSocBtn" class="secondary">Save Social Lead to DB</button>
    <div id="socStatus" style="margin-top:6px;font-size:12px;color:var(--muted)"></div>
  </aside>

  <main class="panel">
    <div class="tabs">
      <button class="tab active" data-tab="shortlist">Ranked Shortlist</button>
      <button class="tab" data-tab="corridor">Corridor Map</button>
      <button class="tab" data-tab="diligence">Diligence Drawer</button>
      <button class="tab" data-tab="badha">Bādha &amp; Risk Audit</button>
    </div>
    <div id="viewContainer"></div>
  </main>
</div>

<script>
let lastSearch = null;
let selectedParcelId = null;
let currentTab = 'shortlist';

async function saveAndSearch() {
  const role = document.getElementById('roleSelect').value;
  const cfg = {
    buyer_citizenship: document.getElementById('citizenship').value,
    buyer_status: document.getElementById('buyerStatus').value,
    budget_lakhs: Number(document.getElementById('budgetLakhs').value),
    min_acres: Number(document.getElementById('minAcres').value),
    max_acres: Number(document.getElementById('maxAcres').value),
    max_detour_km: Number(document.getElementById('maxDetour').value),
    active_role: role,
  };
  const cfgRes = await fetch('/api/config', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ role, config: cfg }),
  });
  const cfgData = await cfgRes.json();
  document.getElementById('cfgStatus').textContent = cfgRes.ok
    ? 'Config saved (' + role + ')'
    : 'Config blocked: ' + (cfgData.error || cfgRes.status);

  const searchRes = await fetch('/api/search', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      corridor: 'Pune-Sangli',
      min_acres: cfg.min_acres,
      max_acres: cfg.max_acres,
      max_budget_lakhs: cfg.budget_lakhs,
      max_detour_km: cfg.max_detour_km,
      config: cfg,
    }),
  });
  lastSearch = await searchRes.json();
  if (!selectedParcelId && lastSearch.candidates && lastSearch.candidates.length) {
    selectedParcelId = lastSearch.candidates[0].parcel_id;
  }
  renderTab();
}

async function renderTab() {
  const box = document.getElementById('viewContainer');
  const candidates = (lastSearch && lastSearch.candidates) || [];
  if (currentTab === 'shortlist') {
    if (!candidates.length) {
      box.innerHTML = '<div class="alert warn">No matching candidates under current criteria.</div>';
      return;
    }
    box.innerHTML = '<div class="grid">' + candidates.map(c => {
      const isOk = c.eligible !== undefined ? c.eligible : !(c.vetoes && c.vetoes.length);
      const sizeTxt = c.acres != null ? `${c.acres} Acres` : `${c.area_gunthas} Gunthas`;
      const priceTxt = c.all_in_lakhs != null ? c.all_in_lakhs : c.quoted_lakhs;
      const scoreTxt = c.score != null ? ` • Score ${c.score}` : '';
      return `
      <div class="card">
        <h4><span>${c.parcel_id} — ${c.taluka}</span><span class="pill ${isOk ? 'ok' : 'bad'}">${isOk ? 'ELIGIBLE' : 'VETOED'}</span></h4>
        <div style="font-size:12px;color:var(--muted)">${sizeTxt} • ₹${priceTxt}L${scoreTxt} • ${c.water || 'Bagayat'}</div>
        ${(c.vetoes && c.vetoes.length) ? `<div class="alert danger">${c.vetoes.join(', ')}</div>` : ''}
        <button class="secondary" onclick="openDiligence('${c.parcel_id}')">Inspect 7/12 &amp; Risk Audit</button>
      </div>`;
    }).join('') + '</div>';
  } else if (currentTab === 'corridor') {
    const routeUrl = 'https://www.google.com/maps/dir/Pune,+Maharashtra/18.0404,74.1872/18.0285,74.2472/17.9922,74.2196/17.9911,74.4318';
    box.innerHTML = '<h3>Pune–Phaltan–Sangli Corridor &amp; Visit Route</h3>'
      + `<div class="alert ok"><strong>Tomorrow\'s Phaltan Visit Route:</strong> Pune → Lonand (7 km Palkhi Hwy) → Taradgaon (Saswad–Phaltan Rd) → Aradgaon → Phaltan &nbsp; <a href="${routeUrl}" target="_blank" style="color:#86efac">Open Multi-Stop Route in Google Maps ↗</a></div>`
      + candidates.map(c =>
      `<div class="card" style="margin-bottom:8px"><strong>${c.taluka} (${c.parcel_id})</strong> — ${c.acres != null ? c.acres + ' Acres' : c.detour_km + ' km detour'} • ₹${c.all_in_lakhs ?? c.quoted_lakhs}L</div>`
    ).join('');
  } else if (currentTab === 'diligence') {
    if (!selectedParcelId) { box.innerHTML = '<p>Select a parcel first.</p>'; return; }
    const role = document.getElementById('roleSelect').value;
    const res = await fetch('/api/diligence/' + encodeURIComponent(selectedParcelId) + '?role=' + encodeURIComponent(role));
    const data = await res.json();
    if (!res.ok) {
      box.innerHTML = `<div class="alert danger">HTTP ${res.status}: ${data.error}</div>`;
      return;
    }
    box.innerHTML = `<h3>Diligence Clearance Gate: ${selectedParcelId}</h3><pre>${JSON.stringify(data, null, 2)}</pre>`;
  } else if (currentTab === 'badha') {
    if (!selectedParcelId) { box.innerHTML = '<p>Select a parcel first.</p>'; return; }
    const res = await fetch('/api/risk-audit/' + encodeURIComponent(selectedParcelId));
    const data = await res.json();
    box.innerHTML = `<h3>Bādha &amp; Deśācāra Risk Audit: ${selectedParcelId}</h3><pre>${JSON.stringify(data, null, 2)}</pre>`;
  }
}

function openDiligence(id) {
  selectedParcelId = id;
  currentTab = 'diligence';
  document.querySelectorAll('.tab').forEach(t => t.classList.toggle('active', t.dataset.tab === 'diligence'));
  renderTab();
}

document.querySelectorAll('.tab').forEach(btn => {
  btn.addEventListener('click', () => {
    currentTab = btn.dataset.tab;
    document.querySelectorAll('.tab').forEach(t => t.classList.toggle('active', t === btn));
    renderTab();
  });
});
document.getElementById('saveCfgBtn').addEventListener('click', saveAndSearch);
document.getElementById('roleSelect').addEventListener('change', saveAndSearch);
document.getElementById('ingestSocBtn').addEventListener('click', async () => {
  const payload = {
    platform: document.getElementById('socPlatform').value,
    taluka: document.getElementById('socTaluka').value,
    acres: Number(document.getElementById('socAcres').value),
    quoted_lakhs: Number(document.getElementById('socLakhs').value),
    source_url: document.getElementById('socUrl').value,
  };
  const res = await fetch('/api/ingest-social', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  document.getElementById('socStatus').textContent = res.ok
    ? 'Saved ' + data.parcel.parcel_id + ' (SAMSAYA — verify 7/12)'
    : 'Error: ' + (data.error || res.status);
  saveAndSearch();
});
saveAndSearch();
</script>
</body>
</html>
"""


class PropertySearchHandler(BaseHTTPRequestHandler):
    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(_to_jsonable(payload), indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/":
            body = INDEX_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if parsed.path == "/api/shortlist":
            self._send_json(200, SHORTLIST_CTRL.list())
            return
        if parsed.path.startswith("/api/diligence/"):
            parcel_id = parsed.path.split("/api/diligence/", 1)[1]
            role = parse_qs(parsed.query).get("role", ["LEGAL_ADVOCATE"])[0]
            res = DILIGENCE_CTRL.get_diligence(parcel_id, role=role, cfg=ACTIVE_CFG)
            self._send_json(int(res.get("status", 200)), res)
            return
        if parsed.path.startswith("/api/risk-audit/"):
            parcel_id = parsed.path.split("/api/risk-audit/", 1)[1]
            res = RISK_CTRL.audit(parcel_id, cfg=ACTIVE_CFG)
            self._send_json(int(res.get("status", 200)), res)
            return
        self._send_json(404, {"error": f"Not found: {parsed.path}"})

    def do_POST(self) -> None:  # noqa: N802
        if self.path == "/api/search":
            data = self._read_json()
            cfg_raw = data.get("config") or {}
            cfg = EngineConfig(**{k: v for k, v in cfg_raw.items() if hasattr(EngineConfig, k)}) if cfg_raw else ACTIVE_CFG
            query = ParcelSearchQuery(
                corridor=data.get("corridor", "Pune-Sangli"),
                min_acres=float(data.get("min_acres", 1.0)),
                max_acres=float(data.get("max_acres", 2.0)),
                max_budget_lakhs=float(data.get("max_budget_lakhs", 50.0)),
                max_detour_km=float(data.get("max_detour_km", 15.0)),
            )
            res = SEARCH_CTRL.search(query, cfg=cfg)
            self._send_json(int(res.get("status", 200)), res)
            return
        if self.path == "/api/ingest-social":
            data = self._read_json()
            plat = str(data.get("platform", "IG")).upper()
            taluka = str(data.get("taluka", "Phaltan")).strip() or "Phaltan"
            acres = float(data.get("acres", 1.5))
            lakhs = float(data.get("quoted_lakhs", 45.0))
            url = str(data.get("source_url", "")).strip()
            pid = f"{plat}_{taluka.upper().replace(' ', '_')}_{abs(hash(url or taluka)) % 10000:04d}"
            parcel = PARCEL_REPO.save_parcel(
                ParcelCandidate(
                    parcel_id=pid,
                    taluka=taluka,
                    area_gunthas=round(acres * 40.0, 2),
                    quoted_lakhs=lakhs,
                    water=f"Verify on 7/12 ({plat} Social Lead)",
                    road=f"Verify physical access ({plat})",
                    detour_km=float(data.get("detour_km", 10.0)),
                    source_url=url,
                )
            )
            self._send_json(201, {"status": 201, "pramana_tier": "SAMSAYA", "parcel": parcel})
            return
        self._send_json(404, {"error": f"Not found: {self.path}"})

    def do_PUT(self) -> None:  # noqa: N802
        global ACTIVE_CFG
        if self.path == "/api/config":
            data = self._read_json()
            role = data.get("role", "PRIMARY_BUYER")
            cfg_raw = data.get("config") or {}
            cfg = EngineConfig(**{k: v for k, v in cfg_raw.items() if hasattr(EngineConfig, k)})
            try:
                res = CONFIG_CTRL.put_config(cfg, role=role)
                ACTIVE_CFG = cfg
                self._send_json(200, res)
            except PermissionError as exc:
                self._send_json(403, {"status": 403, "error": str(exc)})
            return
        self._send_json(404, {"error": f"Not found: {self.path}"})


def main(host: str = "127.0.0.1", port: int = 8765) -> None:
    server = ThreadingHTTPServer((host, port), PropertySearchHandler)
    print(f"Property Search App running at http://{host}:{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
