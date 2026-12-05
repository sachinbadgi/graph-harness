# Learnings: Spec-First Scientific Calculator Experiment in SYMPHONY-SVTS

**Date:** 2026-12-06  
**Artifacts:**
- Specs: [`examples/scientific_calculator/how.yaml`](../../examples/scientific_calculator/how.yaml), [`examples/scientific_calculator/what.yaml`](../../examples/scientific_calculator/what.yaml)
- Backend: [`calculator_app/app.py`](../../calculator_app/app.py)
- React Frontend: [`calculator_react/src/App.jsx`](../../calculator_react/src/App.jsx), [`calculator_react/src/App.css`](../../calculator_react/src/App.css)
- Generated Tests: [`tests/generated/scientific_calculator/`](../../tests/generated/scientific_calculator/)

---

## 1. 100% Spec Coverage & Green Tests != A Fully Functional App
In Phase 1, we authored `how.yaml` + `what.yaml`, achieved `1.0` across every SVTS coverage gate (`binding_satisfaction`, `how_node_coverage`, `how_edge_coverage`, `ui_edge_coverage`, `rbac_matrix_coverage`), generated 13 deterministic pytest tests, and implemented the minimal `calculator_app/app.py` to turn all 13 tests **GREEN** (`13 passed in 0.81s`).

Inspecting the resulting app via Playwright exposed three concrete gaps:
1. **API Contract Distortion from Graph Edges:** Chaining `How_ApiEval -> How_ApiHistory` in `how.yaml` caused the 1p generator to assert `expect(response).to_be_ok()` (`200`) on `POST /api/eval` and move the binding's `expect_status: 400` / `assert_payload` onto `GET /api/history`. Passing the test literally meant `/api/eval` returned `200` on `10 / 0` while `/api/history` replayed `400`.
2. **Bare-Minimum UI:** Because `what.yaml` only bound `Expression`, `Evaluate`, and `Clear History`, Playwright found only 3 interactive elements on `/`—no scientific keypad buttons (`sin`, `cos`, `sqrt`, `0–9`) and no history hydration on reload.
3. **Host/Port Coupling:** Root `tests/conftest.py` binds `example_app` to an ephemeral port via `live_app_url`, whereas generated API tests read `base_url` (`http://127.0.0.1:8000`), requiring a local `conftest.py` override for Playwright UI tests.

---

## 2. How We Fixed the Real-World Gaps
1. **Separate Error Flows from Stateful Chains in `how.yaml`:** Adding `How_ApiEvalError` (`expect_status: 400`) off `How_ApiHistory -> How_ApiEvalError` ensured `POST /api/eval` asserts `400` directly on invalid inputs while `GET /api/history` always returns `200`.
2. **Enforce UI Component Contracts with `aria_snapshot` + React:** Adding a W3C `aria_snapshot` tree to `How_CalcHome` (27 controls across `Scientific Functions` and `Keypad` groups) caused `behavior.py` to emit `to_match_aria_snapshot(...)` assertions. Building a React + Vite frontend (`calculator_react/`) against those generated tests produced a full, styled scientific calculator (`14/14` tests passing in `0.91s`).
3. **Live Empirical Verification:** Visible Chromium Playwright walkthrough + API edge-case checks confirmed keypad clicks (`sin(0) = 0`, `7*(8+2) = 70`), history persistence across `page.reload()`, UI error banners (`division_by_zero`, `domain_error`, `invalid_expression`), and safe AST evaluation rejecting `__import__('os').system('id')`. Remaining minor UX polish: `^` exponentiation (currently `**` / `pow`) and a backspace / `DEG-RAD` toggle.

---

## 3. Avoiding `how.yaml` Bloat in Larger Projects
Embedding 27 buttons inline in `how.yaml` works for a single-screen experiment, but is noisy at scale. Four cleaner patterns in `SYMPHONY-SVTS`:
1. **Landmark-Only `how.yaml` + UX Component Library:** Keep `aria_snapshot` in `how.yaml` to the primary heading landmark and key flow actions; let a standardized React UX component library + its own Playwright component tests verify button grids and visual layout.
2. **Modular YAML Splitting:** `load_spec_directory()` (`src/symphony_svts/schema.py`) recursively merges `**/*.yaml`, allowing `how/` and `what/` to be split into small per-feature files.
3. **Input Parameterization (`bindings[].inputs`):** One `How_ApiEval` node powered 7+ distinct math and error rules in `what.yaml` without duplicating `How` nodes.
4. **Auto-Scaffolding (`cli scaffold`):** Generate `How` nodes deterministically from OpenAPI or Playwright UI discovery rather than hand-authoring them.
