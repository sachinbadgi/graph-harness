# Ayurveda Knowledge Graph Domain Layer & Workbench Design

**Date:** 2026-12-08
**Branch:** `feat/ayurveda-kg` (branched from `ui-enhancements`)
**Reference:** [Sanskrit and Ayurveda Knowledge Graph Architecture Guide.md](../Sanskrit%20and%20Ayurveda%20Knowledge%20Graph%20Architecture%20Guide.md)

---

## 1. Goal & Architectural Principles

Build an offline-first, 100% deterministic **Ayurveda Core Engine** as a first-class domain layer inside SYMPHONY-SVTS (`src/symphony_svts/ayurveda/`), mirroring `src/symphony_svts/finance/`, paired with a zero-dependency Python HTTP server (`ayurveda_app/`), an interactive React workbench (`ayurveda_react/`), and Dual-Graph SVTS verification specs (`examples/ayurveda/`).

### Core Invariants
1. **100% Deterministic & Zero-LLM:** All Sanskrit transliteration/segmentation, *karaka* mapping, triple staging, RGVV scoring, *Nidana–Chikitsa* reasoning, and KG persistence run deterministically without LLM calls.
2. **Core-to-Domain Decoupling:** Core `src/symphony_svts/*.py` never imports `symphony_svts.ayurveda`.
3. **Mutual Module Isolation:** Domain modules (`ayurjnanam`, `sanskrit`, `dravyaguna`, `chikitsa`) are mutually decoupled; only `kg.py` and `dispatcher.py` compose them. Enforced by `tests/test_ayurveda_architecture.py` using `pytest-archon`.
4. **Zero External DB Required Out-of-the-Box:** Embedded `sqlite3` + `networkx.MultiDiGraph` store hydrated from a curated offline seed corpus, with deterministic Neo4j Cypher, RDF Turtle, and JSON-LD exporters and optional CLI importers for external `vidyut`/DCS/IMPPAT/GRAYU datasets.

---

## 2. Architecture Overview

```
examples/ayurveda/ (how.yaml + what.yaml)
        │
        ▼ (SVTS lint / coverage / generate -> tests/generated/)
ayurveda_react/ (Vite + React UI: KG Explorer, Dravyaguna, Nidana-Chikitsa, Sanskrit Ingestion)
        │
        ▼ (REST / JSON)
ayurveda_app/ (Zero-dependency ThreadingHTTPServer + Role Auth: Practitioner, Scholar, Curator)
        │
        ▼
src/symphony_svts/ayurveda/ (Domain Layer)
  ├── ayurjnanam.py   # Āyurjñānam 25-entity / 29-relation ontology, Nighantu synonyms, MeSH/DOID
  ├── sanskrit.py     # 4-Boundary Sanskrit-to-KG pipeline (SLP1, sandhi/karaka, staging, URIs)
  ├── dravyaguna.py   # RGVV (Rasa-Guna-Virya-Vipaka), Dosha-karma, phytochemicals
  ├── chikitsa.py     # Nidana -> Samprapti -> Lakshana -> Roga -> Yoga -> Anupana + Apathya
  ├── kg.py           # Embedded SQLite + NetworkX MultiDiGraph + Cypher/RDF/JSON-LD export
  └── dispatcher.py   # AyurvedaStandardDispatcher + AyurvedaInvariantComposer (2i gates)
        │
        ▼
standards/ayurveda/ (Curated seed corpus: Charaka, Bhavaprakasha, Ashtanga Hridaya, IMPPAT/GRAYU schemas)
```

---

## 3. Domain Layer Modules (`src/symphony_svts/ayurveda/`)

### 3.1 `ayurjnanam.py` (Ontology & Synonym Registry)
- Defines canonical **25 entity types** (`Dravya`, `Yoga`, `Phytochemical`, `Rasa`, `Guna`, `Virya`, `Vipaka`, `Dosha`, `Dhatu`, `Srotas`, `Mala`, `Agni`, `Nidana`, `Samprapti`, `Lakshana`, `Roga`, `Anupana`, `Matra`, `Pathya`, `Apathya`, `Karma`, `Shloka`, `Corpus`, `ProteinTarget`, `NighantuParyaya`) and **29 relation types** (`HAS_RASA`, `HAS_GUNA`, `HAS_VIRYA`, `HAS_VIPAKA`, `PACIFIES_DOSHA`, `AGGRAVATES_DOSHA`, `INDICATED_IN`, `CONTRAINDICATED_IN`, `CONTAINS_DRAVYA`, `CONTAINS_PHYTOCHEMICAL`, `TARGETS_PROTEIN`, `CAUSES_SAMPRAPTI`, `MANIFESTS_LAKSHANA`, `REQUIRES_ANUPANA`, `HAS_SYNONYM`, `ATTESTED_IN`, `MAPPED_TO_MESH`, `MAPPED_TO_DOID`, etc.).
- Provides `AyurvedaOntologyIndex`, `validate_ayurveda_ref()`, and *Nighantu* *paryaya* (synonym) resolution to canonical node IDs.

### 3.2 `sanskrit.py` (4-Boundary Sanskrit-to-KG Pipeline)
- **Boundary 1 (`Text -> URI + SLP1`):** Deterministic Devanagari/IAST ↔ SLP1 transliterator (with optional `vidyut.lipi` adapter when installed) + hierarchical provenance URIs (`corpus:text:chapter:verse:pada:token_idx`).
- **Boundary 2 (`Tokens -> Disambiguated Parse`):** *Sandhi*/*samasa* segmentation + Paninian *vibhakti*/*karaka* role resolution (*Prathama*, *Dvitiya*, *Tritiya*, *Panchami*, *Shashthi*, *Saptami*).
- **Boundary 3 (`Parse -> Typed Staged Triples`):** Emits staged triples tagged with epistemic assertion types (`ASSERTED_ACTION`, `DOCTRINAL_IDENTITY`, `ATTRIBUTIVE_GENITIVE`, `COMPOUND_INTERNAL`, `ANAPHORIC_CARRIED`) and enforces a **lemma-grounding gate**.
- **Boundary 4 (`Staged Triples -> Verified KG`):** Schema domain/range validation and entity resolution before commit (or curator review queue).

### 3.3 `dravyaguna.py` (Pharmacology Evaluator)
- Evaluates *Dravya* and *Yoga* properties across *Rasa* (6 tastes), *Guna* (20 qualities), *Virya* (*Ushna*/*Shita*), *Vipaka* (*Madhura*/*Amla*/*Katu*), and *Dosha-karma* net scores.
- Resolves phytochemicals, protein targets, and `MeSH`/`DOID` mappings.

### 3.4 `chikitsa.py` (Nidana–Chikitsa Clinical State Reasoner)
- Evaluates clinical chains: `Nidana -> Samprapti -> Lakshana -> Roga -> Yoga/Dravya -> Anupana`.
- Checks *Prakriti*/*Dosha* compatibility and flags *Apathya* (contraindications) deterministically.

### 3.5 `kg.py` (Embedded Knowledge Graph Store & Exporters)
- Persists nodes, edges, provenance records, and staged triples in `sqlite3`, hydrating a `networkx.MultiDiGraph` for fast multi-hop traversals and subgraph neighborhood extraction.
- Exports to **Neo4j Cypher**, **RDF/Turtle**, and **JSON-LD**.

### 3.6 `dispatcher.py` (Dispatcher & 2i Invariant Composer)
- `AyurvedaStandardDispatcher`: Routes SVTS spec nodes to `AYURJNANAM`, `SANSKRIT_NLP`, `DRAVYAGUNA`, or `CHIKITSA`.
- `AyurvedaInvariantComposer`: Evaluates `2i` convergence gates (e.g., `Patient Dosha/Nidana ∩ Dravya RGVV/Apathya`) returning structured safety & efficacy results.

---

## 4. Application, UI, and Verification

- **`ayurveda_app/app.py`:** Zero-dependency `ThreadingHTTPServer` with session auth (`Practitioner`, `Scholar`, `Curator`), serving REST endpoints (`/api/health`, `/api/kg/search`, `/api/kg/neighborhood`, `/api/dravyaguna/evaluate`, `/api/chikitsa/advise`, `/api/sanskrit/ingest`, `/api/sanskrit/staged`, `/api/sanskrit/approve`, `/api/export/cypher`, `/api/export/rdf`) and static React build.
- **`ayurveda_react/`:** 4-tab Vite + React workbench:
  1. *KG Explorer* (search, interactive SVG neighborhood graph, provenance inspector)
  2. *Dravyaguna & Formulations* (RGVV matrix, *Dosha-karma*, phytochemicals & MeSH/DOID)
  3. *Nidana–Chikitsa Advisor* (symptom/dosha input -> treatment chain + *Anupana* + *Apathya* alerts)
  4. *Sanskrit Ingestion & Curation* (4-boundary parse view + staged triple approve/reject)
- **`examples/ayurveda/`:** `how.yaml` + `what.yaml` Dual-Graph specs achieving `1.0` coverage across all matrices and generating Playwright E2E tests in `tests/generated/`.
- **`tests/test_ayurveda_architecture.py`:** ArchUnit-style module isolation, boundary matrix, and zero-LLM checks.
