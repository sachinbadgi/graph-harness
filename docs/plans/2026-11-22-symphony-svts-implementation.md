# SYMPHONY-SVTS Framework Implementation Plan

> **For Antigravity:** REQUIRED SUB-SKILL: Load executing-plans to implement this plan task-by-task.

**Goal:** Build and validate the end-to-end SYMPHONY-SVTS framework against a self-contained, real-world example web application, exercising all 6 reasoning topologies, Playwright Aria Snapshots, native API tests, and deterministic behavior bindings with minimal repository code footprint.

**Architecture:** A decoupled 3-layer architecture where the Requirements Knowledge Graph (`spec.yaml`) captures purely "Why & What", the Behavior Registry in the Graph Commitment Layer (GCL) binds operational "How" via config or code, and Playwright executes Aria Snapshots and native `page.request` calls.

**Tech Stack:** Python 3.14, `networkx`, `pydantic`, `Jinja2`, `PyYAML`, `pytest`, `pytest-playwright`, `playwright`, `pytest-archon`.

---

### Task 1: Real-World Example Web Application (`example_app/app.py`)

**Files:**
- Create: `example_app/app.py`
- Test: `tests/test_example_app.py`

**Step 1: Write the test verifying the example web application**
Write `tests/test_example_app.py` testing the web app routes:
- `/` (Catalog page with W3C accessible headings, cart total, and buttons)
- `/login` (Accessible login form)
- `/dashboard` (User dashboard with role info)
- `/admin` (Protected admin panel)
- `/api/health` & `/api/cart` (JSON API endpoints)

**Step 2: Run test to verify it fails**
Run: `.venv/bin/pytest tests/test_example_app.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'example_app'`

**Step 3: Implement minimal lightweight web app in `example_app/app.py`**
Build a pure standard-library or lightweight WSGI/HTTP server with semantic HTML and JSON API endpoints.

**Step 4: Run test to verify it passes**
Run: `.venv/bin/pytest tests/test_example_app.py -v`
Expected: PASS

---

### Task 2: Real-World Requirements Knowledge Graph (`examples/ecommerce_spec.yaml`)

**Files:**
- Create: `examples/ecommerce_spec.yaml`
- Test: `tests/test_spec_validation.py`

**Step 1: Write the test verifying the YAML schema validation**
Write `tests/test_spec_validation.py` checking that `examples/ecommerce_spec.yaml`:
- Validates against `DomainSpec` Pydantic model.
- Contains the 6 SVTS reasoning motifs:
  - `1p`: Anonymous view of catalog.
  - `2p`: User authentication -> Dashboard.
  - `3p`: Cart -> Checkout -> Order confirmation.
  - `2i`: Gold Tier AND Cart >= $100 -> Free shipping badge.
  - `ip`: Admin role + billing permission -> Billing dashboard.
  - `pi`: Guest accessing `/admin` -> 403 redirect to `/login?redirect=%2Fadmin`.
- Enforces DAG acyclicity (`nx.is_directed_acyclic_graph`).

**Step 2: Run test to verify it fails**
Run: `.venv/bin/pytest tests/test_spec_validation.py -v`
Expected: FAIL with file not found.

**Step 3: Author `examples/ecommerce_spec.yaml`**
Write the complete declarative "Why & What" specification without any DOM selectors or driver code.

**Step 4: Run test to verify it passes**
Run: `.venv/bin/pytest tests/test_spec_validation.py -v`
Expected: PASS

---

### Task 3: Interactive Web Server Pytest Fixture (`tests/conftest.py`)

**Files:**
- Modify: `tests/conftest.py`
- Test: `tests/test_server_fixture.py`

**Step 1: Write test verifying server fixture**
Write `tests/test_server_fixture.py` ensuring the example app server starts on a random free port and serves live responses to Playwright.

**Step 2: Run test to verify it fails**
Run: `.venv/bin/pytest tests/test_server_fixture.py -v`
Expected: FAIL (fixture not defined).

**Step 3: Implement background live server fixture in `tests/conftest.py`**
Use Python's `threading` and `http.server` to spin up the example app on an ephemeral port, passing `base_url` to Playwright.

**Step 4: Run test to verify it passes**
Run: `.venv/bin/pytest tests/test_server_fixture.py -v`
Expected: PASS

---

### Task 4: Enhance Behavior Registry & Code Generator for Live Form Actions

**Files:**
- Modify: `src/symphony_svts/behavior.py`
- Modify: `src/symphony_svts/codegen.py`
- Test: `tests/test_behavior_codegen.py`

**Step 1: Write test for action generation**
Test that relation behaviors handle form input fills (`fill`), button clicks (`click`), and query params.

**Step 2: Run test to verify it fails**
Run: `.venv/bin/pytest tests/test_behavior_codegen.py -v`
Expected: FAIL with missing action rendering.

**Step 3: Implement behavioral action handlers**
Add standard behavioral mappings for `AUTHENTICATES_AT`, `TRANSITIONS_TO`, and `CALLS_ENDPOINT`.

**Step 4: Run test to verify it passes**
Run: `.venv/bin/pytest tests/test_behavior_codegen.py -v`
Expected: PASS

---

### Task 5: Live End-to-End Verification Against Example Web App

**Files:**
- Create: `tests/test_live_e2e_svts.py`

**Step 1: Write the live E2E test**
Synthesize tests from `examples/ecommerce_spec.yaml` and execute them live in Chromium with Playwright:
- Assert Aria Snapshots match the actual rendered DOM.
- Assert API requests verify health and orders.
- Assert security barrier triggers access denial.
- Assert boundary values around the $100.00 free shipping threshold pass/fail as expected.

**Step 2: Run test and observe output**
Run: `.venv/bin/pytest tests/test_live_e2e_svts.py -v`
Expected: PASS (all 6 topologies verified on live app).

---

### Task 6: Run Full Architectural & Contract Verification

**Files:**
- Test: `tests/test_architecture.py`
- Test: `tests/test_svts_contract.py`
- Test: All tests

**Step 1: Run complete test suite**
Run: `.venv/bin/pytest -v`
Expected: 100% PASS with ArchUnit compliance and glue code budget intact (< 350 LOC).
