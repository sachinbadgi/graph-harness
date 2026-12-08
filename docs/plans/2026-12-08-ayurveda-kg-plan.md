# Ayurveda Knowledge Graph Domain Layer & Workbench Implementation Plan

> **For Antigravity:** REQUIRED SUB-SKILL: Load executing-plans to implement this plan task-by-task.

**Goal:** Build the `symphony_svts.ayurveda` domain layer (Āyurjñānam ontology, 4-boundary Sanskrit-to-KG pipeline, Dravyaguna evaluator, Nidana–Chikitsa clinical reasoner, embedded SQLite+NetworkX KG store, and 2i dispatcher), plus `ayurveda_app/`, `ayurveda_react/`, `examples/ayurveda/` Dual-Graph specs, and `tests/test_ayurveda_architecture.py`.

**Architecture:** Mirrors `src/symphony_svts/finance/` with strict mutual isolation between domain modules (`ayurjnanam`, `sanskrit`, `dravyaguna`, `chikitsa`), zero LLM calls, and an offline-first curated seed corpus (`standards/ayurveda/seed_corpus.json`) hydrated into an embedded `sqlite3` + `networkx.MultiDiGraph` store. The HTTP server (`ayurveda_app/app.py`) and React UI (`ayurveda_react/`) expose all 4 modules and are verified deterministically via SYMPHONY-SVTS Dual-Graph specs (`examples/ayurveda/`).

**Tech Stack:** Python 3.10+, `networkx`, `pydantic`, `sqlite3`, `pytest`, `pytest-archon`, `pytest-playwright`, React + Vite.

---

### Path & Architecture Conventions
- **Domain layer:** `src/symphony_svts/ayurveda/{__init__.py,ayurjnanam.py,sanskrit.py,dravyaguna.py,chikitsa.py,kg.py,dispatcher.py}`
- **Reference seed & ontology:** `standards/ayurveda/seed_corpus.json`
- **HTTP server:** `ayurveda_app/{__init__.py,app.py}`
- **React frontend:** `ayurveda_react/{package.json,vite.config.js,index.html,src/...}`
- **Dual-Graph specs:** `examples/ayurveda/{how.yaml,what.yaml}`
- **Architecture & domain tests:** `tests/test_ayurveda_architecture.py`, `tests/test_ayurveda_domain.py` (Note: never write manual tests importing `ayurveda_app`; all app/E2E tests are generated into `tests/generated/` via `symphony_svts.tooling.cli generate`).

---

### Task 1: Curated Seed Corpus & `ayurjnanam.py` Ontology Index

**Files:**
- Create: `standards/ayurveda/seed_corpus.json`
- Create: `src/symphony_svts/ayurveda/ayurjnanam.py`
- Test: `tests/test_ayurveda_domain.py`

**Step 1: Write the failing test**

```python
from symphony_svts.ayurveda.ayurjnanam import (
    AYURJNANAM_ENTITY_TYPES,
    AYURJNANAM_RELATION_TYPES,
    AyurvedaOntologyIndex,
    validate_ayurveda_ref,
)

def test_ayurjnanam_ontology_counts_and_synonym_resolution():
    assert len(AYURJNANAM_ENTITY_TYPES) == 25
    assert len(AYURJNANAM_RELATION_TYPES) == 29
    idx = AyurvedaOntologyIndex.from_seed()
    assert idx.resolve_synonym("Guduchi") == "dravya:guduci"
    assert idx.resolve_synonym("Amrita") == "dravya:guduci"
    assert validate_ayurveda_ref("AYUR:DRAVYA:GUDUCI", idx) is True
    assert validate_ayurveda_ref("AYUR:UNKNOWN:XYZ", idx) is False
```

**Step 2: Run test to verify it fails**
Run: `.venv/bin/pytest tests/test_ayurveda_domain.py::test_ayurjnanam_ontology_counts_and_synonym_resolution -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'symphony_svts.ayurveda'`

**Step 3: Create `standards/ayurveda/seed_corpus.json` and `src/symphony_svts/ayurveda/ayurjnanam.py`**
- `standards/ayurveda/seed_corpus.json`: Populate ~15 canonical *Dravyas* (*Guduci*, *Ashvagandha*, *Haridra*, *Amalaki*, *Triphala*, *Pippali*, *Shunthi*, *Brahmi*, *Tulsi*, *Arjuna*, *Guggulu*, *Nimba*, *Yashtimadhu*, *Shatavari*, *Kutaki*), formulations (*Triphala Churna*, *Chyawanprash*, *Trikatu*, *Amritarishta*), phytochemicals (*Berberine*, *Withanolides*, *Curcumin*, *Piperine*, *Ascorbic Acid*), protein targets (`TNF`, `NFKB1`, `IL6`, `ACHE`), `MeSH`/`DOID` disease nodes (*Jvara*/`DOID:0050117`, *Prameha*/`DOID:9351`, *Kasa*/`MeSH:D003371`, *Sandhivata*/`DOID:8398`, *Amlapitta*/`MeSH:D005764`), *Nidana*/*Samprapti*/*Lakshana*/*Anupana*/*Apathya* nodes, and Sanskrit *shlokas* with `corpus:text:chapter:verse` URIs.
- `src/symphony_svts/ayurveda/ayurjnanam.py`: Define `AYURJNANAM_ENTITY_TYPES` (25-item `frozenset`), `AYURJNANAM_RELATION_TYPES` (29-item `frozenset`), `AyurvedaOntologyIndex` (loading `seed_corpus.json` or custom dict, resolving *Nighantu* synonyms via normalized SLP1/IAST keys, validating `AYUR:*` and `MeSH:*`/`DOID:*` refs), and `validate_ayurveda_ref()`.

**Step 4: Run test to verify it passes**
Run: `.venv/bin/pytest tests/test_ayurveda_domain.py::test_ayurjnanam_ontology_counts_and_synonym_resolution -v`
Expected: PASS

**Step 5: Commit**
```bash
git add standards/ayurveda/seed_corpus.json src/symphony_svts/ayurveda/__init__.py src/symphony_svts/ayurveda/ayurjnanam.py tests/test_ayurveda_domain.py
git commit -m "feat(ayurveda): add Ayurjnanam 25-entity/29-relation ontology and seed corpus"
```

---

### Task 2: `sanskrit.py` — 4-Boundary Sanskrit-to-KG Pipeline

**Files:**
- Create: `src/symphony_svts/ayurveda/sanskrit.py`
- Modify: `tests/test_ayurveda_domain.py`

**Step 1: Write the failing test**

```python
from symphony_svts.ayurveda.sanskrit import (
    EpistemicType,
    SanskritPipeline,
    to_slp1,
)

def test_four_boundary_sanskrit_pipeline_provenance_and_staging():
    assert to_slp1("guḍūcī") == "guqUcI"
    pipeline = SanskritPipeline()
    result = pipeline.run_verse(
        text="guḍūcī kaṭukā tiktā uṣṇā jvaraharā",
        corpus="bhavaprakasha",
        section="guducyadivarga",
        verse="1.8",
    )
    assert result.uri_prefix == "bhavaprakasha:guducyadivarga:1.8"
    assert len(result.tokens) >= 5
    assert all(t.karaka_role is not None for t in result.tokens)
    assert any(
        tr.predicate == "HAS_RASA" and tr.epistemic_type == EpistemicType.DOCTRINAL_IDENTITY
        for tr in result.staged_triples
    )
```

**Step 2: Run test to verify it fails**
Run: `.venv/bin/pytest tests/test_ayurveda_domain.py::test_four_boundary_sanskrit_pipeline_provenance_and_staging -v`
Expected: FAIL with `ImportError`

**Step 3: Implement `src/symphony_svts/ayurveda/sanskrit.py`**
- Deterministic Devanagari & IAST → `SLP1` transliterator (plus optional `vidyut.lipi` / `vidyut.cheda` hook if `vidyut` is installed in `.venv`, falling back cleanly to built-in deterministic rules).
- Boundary 1: `assign_uris()` producing `corpus:text:chapter:verse:pada:token_idx`.
- Boundary 2: `segment_and_parse()` performing *sandhi*/*samasa* splitting on known Ayurvedic suffixes/compounds and assigning Paninian *vibhakti* + *karaka* roles (`KARTA`, `KARMA`, `KARANA`, `APADANA`, `SAMBANDHA`, `ADHIKARANA`).
- Boundary 3: `stage_triples()` emitting `StagedTriple` objects with `EpistemicType` (`ASSERTED_ACTION`, `DOCTRINAL_IDENTITY`, `ATTRIBUTIVE_GENITIVE`, `COMPOUND_INTERNAL`, `ANAPHORIC_CARRIED`) and enforcing the **lemma-grounding gate** (every triple's subject/object lemma must match a verified token or registered lexicon alias).
- Boundary 4: `validate_staged_triple()` verifying entity/predicate types against allow-lists.

**Step 4: Run test to verify it passes**
Run: `.venv/bin/pytest tests/test_ayurveda_domain.py::test_four_boundary_sanskrit_pipeline_provenance_and_staging -v`
Expected: PASS

**Step 5: Commit**
```bash
git add src/symphony_svts/ayurveda/sanskrit.py tests/test_ayurveda_domain.py
git commit -m "feat(ayurveda): add 4-boundary Sanskrit-to-KG pipeline with SLP1 and karaka staging"
```

---

### Task 3: `dravyaguna.py` — RGVV & Pharmacology Evaluator

**Files:**
- Create: `src/symphony_svts/ayurveda/dravyaguna.py`
- Modify: `tests/test_ayurveda_domain.py`

**Step 1: Write the failing test**

```python
from symphony_svts.ayurveda.dravyaguna import DravyagunaEvaluator, DoshaEffect, DravyaProfile

def test_dravyaguna_rgvv_and_dosha_karma():
    evaluator = DravyagunaEvaluator()
    profile = DravyaProfile(
        id="dravya:guduci",
        name="Guduchi",
        rasas=("Tikta", "Kashaya"),
        gunas=("Laghu", "Snigdha"),
        virya="Ushna",
        vipaka="Madhura",
        dosha_karma={"Vata": -1, "Pitta": -1, "Kapha": -1},
    )
    score = evaluator.evaluate(profile)
    assert score.tridosha_balancing is True
    assert score.net_effect["Pitta"] == DoshaEffect.PACIFIES
```

**Step 2: Run test to verify it fails**
Run: `.venv/bin/pytest tests/test_ayurveda_domain.py::test_dravyaguna_rgvv_and_dosha_karma -v`
Expected: FAIL with `ImportError`

**Step 3: Implement `src/symphony_svts/ayurveda/dravyaguna.py`**
- `DoshaEffect` (`PACIFIES`, `AGGRAVATES`, `NEUTRAL`), `DravyaProfile`, `DravyagunaScore`, `DravyagunaEvaluator`.
- Deterministic RGVV computation: maps *Rasa* (6), *Guna* (20), *Virya* (*Ushna*/*Shita*), *Vipaka* (*Madhura*/*Amla*/*Katu*) to *Vata/Pitta/Kapha* net karma and tridosha-balancing status, plus phytochemical/target aggregation.

**Step 4: Run test to verify it passes**
Run: `.venv/bin/pytest tests/test_ayurveda_domain.py::test_dravyaguna_rgvv_and_dosha_karma -v`
Expected: PASS

**Step 5: Commit**
```bash
git add src/symphony_svts/ayurveda/dravyaguna.py tests/test_ayurveda_domain.py
git commit -m "feat(ayurveda): add Dravyaguna RGVV and Dosha-karma evaluator"
```

---

### Task 4: `chikitsa.py` — Nidana–Chikitsa Clinical Reasoner

**Files:**
- Create: `src/symphony_svts/ayurveda/chikitsa.py`
- Modify: `tests/test_ayurveda_domain.py`

**Step 1: Write the failing test**

```python
from symphony_svts.ayurveda.chikitsa import ChikitsaReasoner, ClinicalCase, ContraindicationStatus

def test_chikitsa_nidana_chain_and_apathya_contraindication():
    reasoner = ChikitsaReasoner()
    case = ClinicalCase(
        prakriti="Pitta",
        aggravated_doshas=("Pitta",),
        lakshanas=("Daha", "Jvara"),
        candidate_dravya="dravya:maricha",
        dravya_virya="Ushna",
        apathya_conditions=("Pitta-vriddhi", "Amlapitta"),
    )
    advisory = reasoner.evaluate_case(case)
    assert advisory.contraindication == ContraindicationStatus.CONTRAINDICATED
    assert len(advisory.warnings) >= 1
```

**Step 2: Run test to verify it fails**
Run: `.venv/bin/pytest tests/test_ayurveda_domain.py::test_chikitsa_nidana_chain_and_apathya_contraindication -v`
Expected: FAIL with `ImportError`

**Step 3: Implement `src/symphony_svts/ayurveda/chikitsa.py`**
- `ContraindicationStatus` (`SAFE`, `CAUTION`, `CONTRAINDICATED`), `ClinicalCase`, `ChikitsaAdvisory`, `ChikitsaReasoner`.
- Evaluates `Nidana -> Samprapti -> Lakshana -> Roga -> Yoga/Dravya -> Anupana`, checks *Prakriti*/*Dosha* compatibility (e.g., *Ushna* *Virya* against *Pitta* aggravation), and flags *Apathya* contraindications.

**Step 4: Run test to verify it passes**
Run: `.venv/bin/pytest tests/test_ayurveda_domain.py::test_chikitsa_nidana_chain_and_apathya_contraindication -v`
Expected: PASS

**Step 5: Commit**
```bash
git add src/symphony_svts/ayurveda/chikitsa.py tests/test_ayurveda_domain.py
git commit -m "feat(ayurveda): add Nidana-Chikitsa clinical state reasoner"
```

---

### Task 5: `kg.py` — Embedded SQLite + NetworkX Store & Exporters

**Files:**
- Create: `src/symphony_svts/ayurveda/kg.py`
- Modify: `tests/test_ayurveda_domain.py`

**Step 1: Write the failing test**

```python
from symphony_svts.ayurveda.kg import AyurvedaKnowledgeGraph

def test_kg_hydration_traversal_and_cypher_rdf_export(tmp_path):
    kg = AyurvedaKnowledgeGraph(db_path=str(tmp_path / "ayurveda.db"))
    kg.bootstrap_seed()
    hood = kg.neighborhood("dravya:guduci", depth=1)
    assert len(hood["nodes"]) >= 3
    assert len(hood["edges"]) >= 2
    cypher = kg.export_cypher()
    assert "MERGE" in cypher and "dravya:guduci" in cypher
    ttl = kg.export_turtle()
    assert "@prefix ayur:" in ttl
```

**Step 2: Run test to verify it fails**
Run: `.venv/bin/pytest tests/test_ayurveda_domain.py::test_kg_hydration_traversal_and_cypher_rdf_export -v`
Expected: FAIL with `ImportError`

**Step 3: Implement `src/symphony_svts/ayurveda/kg.py`**
- `sqlite3` schema (`nodes`, `edges`, `staged_triples`, `provenance`) + `networkx.MultiDiGraph` in-memory index.
- `bootstrap_seed()`, `search()`, `neighborhood(node_id, depth)`, `stage_triple()`, `approve_staged_triple()`, `reject_staged_triple()`, `nidana_chikitsa_paths()`, `export_cypher()`, `export_turtle()`, `export_jsonld()`.

**Step 4: Run test to verify it passes**
Run: `.venv/bin/pytest tests/test_ayurveda_domain.py::test_kg_hydration_traversal_and_cypher_rdf_export -v`
Expected: PASS

**Step 5: Commit**
```bash
git add src/symphony_svts/ayurveda/kg.py tests/test_ayurveda_domain.py
git commit -m "feat(ayurveda): add embedded SQLite+NetworkX KG store with Cypher/RDF export"
```

---

### Task 6: `dispatcher.py` & `__init__.py` — Dispatcher & 2i Invariant Composer

**Files:**
- Create: `src/symphony_svts/ayurveda/dispatcher.py`
- Modify: `src/symphony_svts/ayurveda/__init__.py`
- Modify: `tests/test_ayurveda_domain.py`

**Step 1: Write the failing test**

```python
from symphony_svts.ayurveda import (
    AyurvedaInvariantComposer,
    AyurvedaStandardDispatcher,
    StandardType,
)
from symphony_svts.ayurveda.chikitsa import ClinicalCase
from symphony_svts.ayurveda.dravyaguna import DravyaProfile

def test_dispatcher_and_2i_safety_gate():
    d = AyurvedaStandardDispatcher()
    assert d.route_node({"type": "Dravya"}) == StandardType.DRAVYAGUNA
    assert d.route_node({"type": "Shloka"}) == StandardType.SANSKRIT_NLP
    composer = AyurvedaInvariantComposer()
    gate = composer.evaluate_2i_chikitsa_gate(
        case=ClinicalCase(prakriti="Pitta", aggravated_doshas=("Pitta",), lakshanas=("Jvara",), candidate_dravya="dravya:guduci", dravya_virya="Ushna", apathya_conditions=()),
        profile=DravyaProfile(id="dravya:guduci", name="Guduchi", rasas=("Tikta",), gunas=("Laghu",), virya="Ushna", vipaka="Madhura", dosha_karma={"Vata": -1, "Pitta": -1, "Kapha": -1}),
    )
    assert gate.is_safe is True
```

**Step 2: Run test to verify it fails**
Run: `.venv/bin/pytest tests/test_ayurveda_domain.py::test_dispatcher_and_2i_safety_gate -v`
Expected: FAIL with `ImportError`

**Step 3: Implement `dispatcher.py` and wire `__init__.py`**
- `StandardType` (`AYURJNANAM`, `SANSKRIT_NLP`, `DRAVYAGUNA`, `CHIKITSA`, `KNOWLEDGE_GRAPH`).
- `AyurvedaStandardDispatcher.route_node()` and `AyurvedaInvariantComposer.evaluate_2i_chikitsa_gate()` (evaluating `Dravya RGVV/Dosha-karma ∩ Patient ClinicalCase/Apathya`).

**Step 4: Run test to verify it passes**
Run: `.venv/bin/pytest tests/test_ayurveda_domain.py::test_dispatcher_and_2i_safety_gate -v`
Expected: PASS

**Step 5: Commit**
```bash
git add src/symphony_svts/ayurveda/dispatcher.py src/symphony_svts/ayurveda/__init__.py tests/test_ayurveda_domain.py
git commit -m "feat(ayurveda): add AyurvedaStandardDispatcher and 2i invariant composer"
```

---

### Task 7: `tests/test_ayurveda_architecture.py` — ArchUnit Isolation & Zero-LLM Gates

**Files:**
- Create: `tests/test_ayurveda_architecture.py`
- Modify: `tests/test_architecture.py` (add `"symphony_svts.ayurveda*"` to `test_core_must_not_depend_on_finance_subpackage` or keep dedicated test in `test_ayurveda_architecture.py`)

**Step 1: Write `tests/test_ayurveda_architecture.py`**
- Enforce via `pytest_archon.archrule`:
  1. Core `symphony_svts.{graph,solver,schema,behavior,codegen,dual_graph,plugin,runtime}` must NOT import `symphony_svts.ayurveda*`.
  2. Mutual isolation of `ayurjnanam`, `sanskrit`, `dravyaguna`, and `chikitsa` (none cross-import each other; only `kg` and `dispatcher` compose them).
  3. Zero-LLM / banned library check across `src/symphony_svts/ayurveda/*.py`.
  4. Formal boundary ownership matrix test (disjoint capabilities across `AYURJNANAM`, `SANSKRIT_NLP`, `DRAVYAGUNA`, `CHIKITSA`).

**Step 2: Run architecture tests**
Run: `.venv/bin/pytest tests/test_ayurveda_architecture.py tests/test_architecture.py tests/test_finance_architecture.py -q`
Expected: All PASS

**Step 3: Commit**
```bash
git add tests/test_ayurveda_architecture.py
git commit -m "test(ayurveda): add ArchUnit isolation and zero-LLM architecture tests"
```

---

### Task 8: `ayurveda_app/app.py` — Zero-Dependency HTTP Server

**Files:**
- Create: `ayurveda_app/__init__.py`
- Create: `ayurveda_app/app.py`

**Step 1: Implement `ayurveda_app/app.py`**
- Follow `facility_app/app.py` conventions: `ThreadingHTTPServer`, cookie/header session auth with roles `Practitioner`, `Scholar`, `Curator`.
- Endpoints:
  - `GET /api/health`
  - `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me`
  - `GET /api/kg/search?q=...&type=...`
  - `GET /api/kg/neighborhood?id=...&depth=1`
  - `GET /api/dravyaguna/list`, `POST /api/dravyaguna/evaluate`
  - `POST /api/chikitsa/advise`
  - `POST /api/sanskrit/ingest` (Scholar/Curator), `GET /api/sanskrit/staged`, `POST /api/sanskrit/approve` (Curator only — enforces RBAC barrier `403` for Practitioner/Anonymous)
  - `GET /api/export/cypher`, `GET /api/export/turtle`
- Serves `ayurveda_react/dist/` when built.

**Step 2: Smoke-test server startup**
Run: `.venv/bin/python -c "from ayurveda_app.app import create_app; srv = create_app(port=0); print(srv.server_address); srv.server_close()"`
Expected: Prints `(127.0.0.1, <port>)` and exits 0.

**Step 3: Commit**
```bash
git add ayurveda_app/__init__.py ayurveda_app/app.py
git commit -m "feat(ayurveda-app): add zero-dependency HTTP server backed by Ayurveda KG"
```

---

### Task 9: `ayurveda_react/` — Interactive 4-Module React Workbench

**Files:**
- Create: `ayurveda_react/package.json`, `ayurveda_react/vite.config.js`, `ayurveda_react/index.html`, `ayurveda_react/src/main.jsx`, `ayurveda_react/src/App.jsx`, `ayurveda_react/src/styles.css`

**Step 1: Scaffold and build `ayurveda_react/`**
- Use clean semantic HTML + accessible ARIA headings/roles (`aria_snapshot` compatible for SVTS Playwright assertions).
- 4 tabs:
  1. **KG Explorer** (entity search, interactive SVG neighborhood graph, node/edge provenance card)
  2. **Dravyaguna** (RGVV matrix, *Dosha-karma* badges, phytochemicals & `MeSH`/`DOID` links)
  3. **Nidana–Chikitsa Advisor** (*Prakriti*/*Dosha*/*Lakshana* selector -> deterministic treatment chain + *Anupana* + *Apathya* alerts)
  4. **Sanskrit Ingestion & Curation** (4-boundary parse inspector + Curator staged-triple approve/reject)

**Step 2: Install & build React bundle**
Run: `cd ayurveda_react && npm install && npm run build`
Expected: `dist/` built cleanly with zero errors.

**Step 3: Commit**
```bash
git add ayurveda_react/package.json ayurveda_react/vite.config.js ayurveda_react/index.html ayurveda_react/src/
git commit -m "feat(ayurveda-react): add 4-module Ayurveda KG workbench UI"
```

---

### Task 10: `examples/ayurveda/` Dual-Graph Specs & Live SVTS E2E Verification

**Files:**
- Create: `examples/ayurveda/how.yaml`
- Create: `examples/ayurveda/what.yaml`
- Generate: `tests/generated/test_ayurveda_*.py`

**Step 1: Author `how.yaml` and `what.yaml`**
- `how.yaml`: Roles (`Practitioner`, `Scholar`, `Curator`, `ANONYMOUS`), `ScreenState`s, `ApiEndpointState`s, lifecycle (`STAGED -> VERIFIED -> REJECTED`), keeping all business assertions out of `how.yaml`.
- `what.yaml`: `Requirement`/`Rule`/`ConvergenceGate` nodes + `bindings` with `inputs` and `invariant` assertions (including RBAC `403` barriers for Curator-only triple approval, RGVV evaluation, Nidana–Chikitsa contraindication checks, and UI headings).

**Step 2: Run SVTS lint, coverage, and codegen**
Run:
```bash
.venv/bin/python -m symphony_svts.tooling.cli lint examples/ayurveda
.venv/bin/python -m symphony_svts.tooling.cli coverage examples/ayurveda --report-dir build/reports/ayurveda
.venv/bin/python -m symphony_svts.tooling.cli generate examples/ayurveda --out tests/generated
```
Expected: `lint` passes with 0 errors; `svts-report.json` shows `1.0` across `binding_satisfaction`, `how_node_coverage`, `how_edge_coverage`, `rbac_matrix_coverage`, `auth_matrix_coverage`, `state_matrix_coverage`.

**Step 3: Run generated Playwright E2E tests against live `ayurveda_app` + all architecture tests**
Run:
```bash
.venv/bin/pytest tests/test_ayurveda_architecture.py tests/test_ayurveda_domain.py tests/test_architecture.py tests/test_finance_architecture.py -q
```
And run the generated Playwright suite against a live `ayurveda_app` server.
Expected: 100% PASS.

**Step 4: Commit**
```bash
git add examples/ayurveda/ tests/generated/
git commit -m "feat(ayurveda): add Dual-Graph SVTS specs and generated E2E suite (1.0 coverage)"
```
