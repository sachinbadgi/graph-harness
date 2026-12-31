# Lal Kitab v4 Top-Down UI Redesign & Modularization Design

**Date:** 2026-12-31  
**Status:** Design Proposed (pending final confirmation before Wave 1 spec edits)  
**Repositories:** `graph-harness` (`examples/lal_kitab/`), `lal-kitab-v4` (`lalkitab/ui/`)  
**Guiding Principles:** `karaka-kg` Governance + OMG IFML 1.0 + W3C MBUI / WAI-ARIA APG / ISO 9241-210 + Playwright ARIA + Dark Glassmorphism Visual Fidelity

---

## 1. Goal & Non-Negotiable Constraints

Redesign and modularize the Lal Kitab v4 web UI **from top down**—starting with `karaka-kg` governance and `examples/lal_kitab/{how,what}.yaml` specifications, generating Playwright ARIA tests **RED**, and implementing a clean zero-bundler modular frontend to reach **GREEN**.

- **Preserve Current Look & Feel:** Mimic the existing dark glassmorphism aesthetic closely:
  - Background `#07090e` with subtle radial indigo (`rgba(99,102,241,0.12)`) and gold (`rgba(245,158,11,0.08)`) glows.
  - Glass cards `rgba(18, 24, 38, 0.7)` with `1px solid rgba(255,255,255,0.08)` borders and `12px` radius.
  - Accent palette: Gold `#f59e0b`, Indigo `#6366f1`, Emerald `#10b981`, Ruby `#ef4444`, Cyan `#06b6d4`.
  - Typography: `Outfit` / `Inter` sans-serif stack.
  - Familiar visual signatures: North-Indian diamond SVG charts, Lamp Houses `(1, 7, 9)` pill, bipolar 75-year lifeline track, rounded domain filter pills, protocol banner cards, and confusion-matrix styling.
- **Zero New Build Toolchain:** Stay Python-compiled and statically served by FastAPI (`app.mount("/app", StaticFiles(...))`). Use native ES modules (`<script type="module">`) and split CSS—no Node/Vite/React runtime dependency.
- **Backwards-Compatible Python Facade:** Preserve `compile_css_design_system()`, `compile_javascript_controller()`, `compile_html_template()`, and `generate_web_ui()` in `lalkitab/ui/generator.py` so existing SVTS parity tests (`test_svts_unified_manual_parity_generated.py`) keep working cleanly.

---

## 2. Current Technical Problems Being Eliminated

| Issue | Evidence in Current Codebase | Target Fix |
| :--- | :--- | :--- |
| **6,330-LOC monolith** | `lalkitab/ui/generator.py` embeds all HTML, CSS, and JS in raw Python strings | Slim deterministic compiler facade (~120 LOC) reading clean modular files |
| **1.99 MB `app.js` payload** | 4 inline JSON literals account for **1.81 MB** (`lifeline_milestones` 108 KB, `lifeline_predictions` 1.14 MB, `domain_milestones` 461 KB, `canonical_domain_trajectories` 106 KB) | Extract to `data/default_seed.json` (lazy/cached `fetch`) — >90% smaller JS |
| **Duplicate interactive labels** | All 13 `#annual-domain-filters` buttons duplicate `#domain-filters` labels | Scope each filter bar in its own labeled `role="radiogroup"` / `aria-label` + dedicated Forecast sub-tab |
| **Hidden unrendered panels** | `#secondary-gadgets-container` (`display: none !important`) hides Rules Inspector (`#rules-tbody`), 3-Tier Reactive Kundli (`#reactive-kundli-panel`), EBM gauges, legacy Remedies | Promote **Rules Engine Inspector**, **3-Tier Reactive Kundli**, and **EBM** into Tab 4 (`Rules & 3-Tier Inspector`) |
| **`depth-check --depth L3` L2 failure** | `How_VarshphalView` flagged as generic duplicate screen on `/app/` (no unique control; `#toggle-varshphal-mode` is `display:none`) | Give `Annual Varshphal` its own WAI-ARIA tabpanel and unique interactive controls |
| **Non-semantic modal** | `#enriched-rule-modal` uses `<div style="display:none">` + inline `onclick` | Upgrade to native `<dialog>` with Escape close, focus return, and backdrop light-dismiss |
| **Missing keyboard & ARIA semantics** | Inline styles throughout; missing `role="tablist"` on sub-views, `aria-expanded` on sidebar toggle, `aria-pressed` on filters | Full WAI-ARIA APG keyboard roving tabindex, landmarks, labels, and zero inline layout soup |

---

## 3. Top-Down OMG IFML 1.0 & WAI-ARIA Information Architecture

Aligned with `standards/ifml/ifml_patterns.yaml`, `standards/ifml/mbui_controls.yaml`, and `standards/profiles/how.yaml` (`ifml_worklist_screen`, `ifml_detail_tabs_screen`, WCAG AA):

### Persistent Shell (`MasterSelector`)
- **Top `<header>` (`banner`):** Brand mark (`LK` + `Lal Kitab v4 Engine` + `1952 Goswami Standard`), primary 5-tab `nav[role="tablist"][aria-label="Workspace views"]`, `Export Report` button, deterministic engine version chip.
- **Collapsible `<aside aria-label="Birth Details & Settings">`:** Toggle button with `aria-expanded="true|false"` & `aria-controls="app-sidebar"`, Famous Profiles `combobox`, Full Name (`textbox`), Date/Time/Place of Birth (autocomplete `listbox`), Lat/Lon (`spinbutton`), Calculation System Vedic/KP (`combobox`), `Calculate Lal Kitab Charts` submit button, and Age 1–75 slider (`aria-label="Selected Age"`) with live `Life Ruler` status badge.

### 5 Top-Level Workspace Tabs (`role="tab"` + `aria-controls` + URL Hash Sync)

| # | Tab Label (`#hash`) | IFML Pattern | Content & Preserved Current UI Guidance | Core Accessible Controls & Landmarks |
| :--- | :--- | :--- | :--- | :--- |
| 1 | **Charts & Lifeline** (`#charts`, default) | `OverviewDashboard` | Janam Kundli + Varshphal side-by-side diamond SVGs (Lamp Houses `1,7,9`, Dharmi pill), 75-Year Life Journey track & inspector card, 5-Domain Trendlines `<canvas>` + metrics grid | Scoped `region` headings, visible `Varshphal View` toggle (`aria-pressed`), `role="radiogroup" aria-label="Lifeline domain filter"`, `role="tablist" aria-label="Trajectory domain tabs"` |
| 2 | **Forecasts** (`#forecasts`) | `MasterDetailTabs` | Nested `tablist` (`aria-label="Forecast horizons"`): **Annual Varshphal**, **Monthly & Daily**, **Marriage Timing** | Unique `aria-label="Annual predictions domain filter"`, date input + Month/Day `radiogroup`, accessible 30-day `<table>` inside `<details>` |
| 3 | **Remedies & Parhez** (`#remedies`) | `MasterDetailTabs` | Authentic 1952 Remedies panel, 4-card execution protocol banner (Daylight, 43 Days, Rice-in-Milk, Proxy), 5 category tabs (`Active Upay`, `Strict Parhez`, `Execution Protocols`, `Ancestral Debts (Rin)`, `Marriage Stabilization`) | Mode switch (`role="switch" aria-checked="true"`), category `role="tablist"` |
| 4 | **Rules & 3-Tier Inspector** (`#rules`) | `ListAndDetails` | Unhides **Rules Engine Inspector** (`/api/rules` filterable table), **Canonical 3-Tier Reactive Kundli** (Natal / Varshphal / Transit grid), and **Planetary Energy Model (EBM)** gauges | Search `textbox`, domain `combobox`, semantic `<table>`, native `<dialog id="enriched-rule-modal">` rule inspector |
| 5 | **Public Figures Benchmark** (`#benchmark`) | `OverviewDashboard` | Existing Public Figures confusion-matrix dashboard | Cohort `role="radiogroup"` (`All 13 Domains` / `4 Recorded Domains`), Reload button, accessible `<table>` |

### Deferred Scope Decision
- **`How_RulesInspector` & `How_StateLedger` (3-Tier Reactive Kundli):** **Un-deferred** and actively surfaced in Tab 4 (`Rules & 3-Tier Inspector`).
- **`How_LoginScreen`:** Remains `deferred: true` (API-only `/login` endpoint remains actively verified; no unsolicited auth wall added to the explorer UI).

---

## 4. Zero-Bundler Modular Architecture (`lal-kitab-v4/lalkitab/ui/`)

```text
lalkitab/ui/
├── __init__.py
├── generator.py                  # Slim deterministic compiler facade (~120 LOC)
└── web/
    ├── index.html                # Clean semantic HTML5 shell (5 tabs + native <dialog>)
    ├── data/
    │   └── default_seed.json     # Extracted 1.81 MB default chart/lifeline/trajectory seed
    ├── styles/
    │   ├── tokens.css            # Exact dark glassmorphism color/font/radius/motion tokens
    │   ├── layout.css            # Navbar, collapsible sidebar, responsive grids, @media
    │   ├── components.css        # Glass cards, tabs, pills, badges, tables, <dialog>
    │   └── charts.css            # North-Indian SVG, lifeline track, trajectory canvas, matrix
    └── js/
        ├── main.js               # Bootstrap, form submission, age slider sync, hash routing
        ├── state.js              # Central reactive store (chart, age, domain, active tab)
        ├── api.js                # Typed fetch wrapper for all /api/* and /lal-kitab/* routes
        ├── a11y.js               # Roving tabindex tablists, <dialog> helpers, live regions
        ├── constants.js          # CYCLE_35, YEAR_MATRIX_CLIENT, domain labels
        ├── export.js             # Deterministic diagnostic report export
        ├── charts/
        │   ├── kundli.js         # North-Indian diamond SVG renderer (Lamp/Dharmi badges)
        │   ├── lifeline.js       # 75-Year bipolar milestone track & inspector card
        │   └── trajectories.js   # 5-Domain Trendlines <canvas> + hover/keyboard tooltip
        └── panels/
            ├── forecasts.js      # Annual Varshphal & Monthly/Daily precision forecast
            ├── marriage.js       # Marriage Timing Predictor + 5-day window + 30-day table
            ├── remedies.js       # Authentic 1952 Remedies/Parhez + legacy mode switch
            ├── rules_inspector.js# Rules Engine table (/api/rules), 3-Tier Reactive Kundli, EBM
            └── benchmark.js      # Public Figures Benchmark Matrix controller
```

- **Compatibility Facade:** `compile_css_design_system()` deterministically concatenates `styles/*.css`; `compile_javascript_controller()` deterministically reads/bundles `js/` source summary; `compile_html_template()` reads `index.html`; `generate_web_ui()` syncs `lalkitab/ui/web/` → `outputs/web_ui/`.
- **Error Handling & Observability:** Every async fetch updates an `aria-live="polite"` status region and shows an inline accessible error banner (`role="alert"`)—never silent failures or console-only swallows.

---

## 5. Spec-First Red-Green Implementation Waves

1. **Wave 1 — Tri-Graph Specs & RED Verification (`graph-harness/examples/lal_kitab/`)**
   - Update `how.yaml` (zero new bloat in `what.yaml` — keep existing `Req_Ui*` IDs!):
     - Add explicit `click_tab` sequences matching the 5 top-level tabs and Forecast sub-tabs.
     - Un-defer `How_RulesInspector` and `How_StateLedger` (now visible in Tab 4).
     - Fix `How_VarshphalView` with `click_tab: ["Forecasts", "Annual Varshphal"]` and scoped ARIA snapshot.
     - Tighten `aria_snapshot` assertions to real WAI-ARIA landmarks (`tablist`, `tab`, `tabpanel`, `dialog`, `table`, `region`).
   - Run `lint --strict-completeness`, `coverage`, `depth-check --depth L3`, `karaka_verify_witness`, and `cli generate`.
   - Execute generated Playwright UI tests against the **current** UI and verify **RED** on the new tab/ARIA/inspector contracts.

2. **Wave 2 — Visual Tokens, Split CSS, Data Extraction & Semantic HTML Shell (`lal-kitab-v4/lalkitab/ui/`)**
   - Extract the 4 giant inline JSON lines (1.81 MB) into `web/data/default_seed.json`.
   - Create `web/styles/{tokens,layout,components,charts}.css` preserving exact current palette/typography/glassmorphism.
   - Author clean semantic `web/index.html` with 5 IFML tabs, Forecast sub-tabs, native `<dialog id="enriched-rule-modal">`, zero `#secondary-gadgets-container`, and minimal inline styles.

3. **Wave 3 — Modular ES Controllers & Tab 4 Inspector**
   - Port rendering & API logic out of `generator.py` into focused `web/js/**/*.js` modules with clean `a11y.js` roving tabindex and hash routing.
   - Implement `rules_inspector.js` wired to `GET /api/rules`, `GET /api/rules/{rule_id}` (`<dialog>`), **Canonical 3-Tier Reactive Kundli**, and **EBM gauges**.
   - Slim `generator.py` to the deterministic compiler facade and regenerate `outputs/web_ui/`.

4. **Wave 4 — Full GREEN Verification & Visual Review**
   - Run generated Playwright E2E suite against live FastAPI server → **100% GREEN**.
   - Run `lal-kitab-v4` UI parity tests (`test_svts_unified_manual_parity_generated.py`).
   - Run all `graph-harness` and `karaka-kg` gates (`lint`, `coverage` `1.0`, `depth-check --depth L3`, `karaka_verify_witness`).
   - Perform live visual spot-check comparing dark glassmorphism look-and-feel against the legacy UI.

---

## 6. UI Data Truthfulness & Zero-Stale-Defaults Contract

Added after live audit comparing displayed values against backend APIs and `lk_constants.py`:

- **Real Backend Seed (`data/default_seed.json`):** Regenerated directly from `POST /lal-kitab/generate-birth-chart` for default `Subject A` (`1985-05-15 14:30 New Delhi, India`, `vedic`), including real `ebm_scores`, `fired_rules`, `dharmi_kundli_status`, `soya_ghar_houses`, `pakka_aayu`, `reactive_kundli_overview`, and `lifespan_timeline` — **zero fake placeholder rules or mock EBM scores**.
- **Dharmi Status Normalization:** UI checks `dStat === "Dharmi" || dStat.includes("Active") || dStat.includes("Protected")` so backend `"Active (Protected)"` displays accurately as **`Protected (Dharmi)`**.
- **Live Dynamic Counts Only:**
  - Navbar & Tab 4 rule counts come from `GET /api/rules?limit=100` (`payload.total`, currently `1,536`) — never hardcoded `1,067 Rules`.
  - Famous Profiles badge comes from `GET /public-figures` (`figures.length`, currently `344`) — never hardcoded `490+ Examples`.
  - Marriage Timing badge removes unlinked static recall claims (`60.6% Window Recall (3.6x Lift)` / `60.59% Historical Cohort Recall`) and labels model methodology cleanly.
- **Completed Age vs Running Year Clarity:** Initial HTML defaults avoid contradictory `Year 2026` / `Life Ruler: Jupiter` placeholders; runtime displays exact `timeline[age - 1].year` and `ruler_35yr` unambiguously.

---

## 7. `karaka-kg` & `graph-harness` Governance Gates

- **`karaka_ledger_status`:** Verified valid at session start (`12,007` blocks, `chain_valid: true`).
- **`karaka_check_dharma_gate`:** Checked (`SADHARANA` → `SVADHARMA` specialization: `ALLOWED`, `mahavrata_violated: false`). Re-check before removing any legacy DOM/endpoint contract or keeping `/login` deferred.
- **`karaka_reconcile_samanvaya`:** Harmonized (`ui.standards.ifml_aria`, `ui.scope.current_parity`, `ui.stack.zero_bundler_python_compiler`, `ui.hidden_panels.surface_or_defer` → `HARMONIZED`).
- **`karaka_verify_witness`:** Run raw-disk audit on `examples/lal_kitab` after Wave 1 spec updates and at final closure (`accepted: true, lint_errors: [], regressions: 0`).
- **`graph-harness` SVTS Gates (Wave 1 & Wave 4):**
  - `.venv/bin/python -m symphony_svts.tooling.cli lint examples/lal_kitab --strict-completeness`
  - `.venv/bin/python -m symphony_svts.tooling.cli coverage examples/lal_kitab --report-dir build/reports`
  - `.venv/bin/python -m symphony_svts.tooling.cli depth-check examples/lal_kitab --depth L3`
  - `.venv/bin/python -m symphony_svts.tooling.cli design-check examples/lal_kitab`
  - `.venv/bin/python -m symphony_svts.tooling.cli generate examples/lal_kitab --out build/gen_lal_kitab_ui_topdown`
- **`lal-kitab-v4` Parity Gate (Wave 4):**
  - Confirm `test_svts_unified_manual_parity_generated.py` UI assertions pass and `outputs/web_ui/` matches `lalkitab/ui/web/`.
