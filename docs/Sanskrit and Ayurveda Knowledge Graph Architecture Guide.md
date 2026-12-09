# Converting Classical Sanskrit & Ayurvedic Corpora into High-Accuracy Knowledge Graphs

A technical reference guide covering end-to-end pipelines, computational linguistics bottlenecks, open-source tooling, machine-readable corpora, and existing open Ayurvedic knowledge graphs.

---

## 1\. End-to-End Pipeline for Historical Sanskrit Manuscripts

Converting historical Sanskrit scripts (such as Sharada, Modi, Nandinagari, Grantha, or archaic Devanagari) into a reliable knowledge graph requires separating **script recognition**, **Sanskrit linguistic morphology**, and **semantic graph modeling** into distinct, verifiable stages:

### Stage 1: Manuscript Digitization & Layout Segmentation

* **High-resolution capture:** Scan folios under uniform or raking lighting with minimal skew while preserving margin notes, verse numbers, and commentary boundaries.  
* **Layout & region detection:** Segment main text blocks, marginalia (*tippani*), headers, colophons, and damaged regions prior to character recognition. Colophons carry crucial provenance metadata (scribe, date, location, lineage).  
* **Script normalization:** Transcribe or map non-standard historical scripts into a canonical representation such as **IAST** or **SLP1** so downstream tools operate on uniform characters.

### Stage 2: Historical Script OCR & Verification

* **Domain-tuned OCR:** Generic OCR struggles with historical conjuncts (*samyuktakshara*) and worn palm-leaf/paper textures. Use vision-encoder-decoder or CRNN/BLSTM models fine-tuned on historical manuscript benchmarks.  
* **Confidence gating:** Flag low-confidence lines or ambiguous ligatures for human-in-the-loop verification before running morphological analysis, keeping bounding boxes and confidence scores attached to every line.

### Stage 3: Sanskrit Linguistic Normalization

* **Sandhi splitting (*sandhi-viccheda*):** Split fused vowel and consonant junctions back into constituent words.  
* **Compound (*samasa*) analysis & morphological tagging:** Identify *vibhakti* (case), *vacana* (number), *linga* (gender), and verbal roots/tenses (*dhatu* / *lakara*). Grammatical *karaka* roles (agent/*karta*, object/*karma*, instrument/*karana*) map naturally to directed graph edges.  
* **Canonical lemmatization:** Normalize archaic orthography and scribal variants to canonical dictionary lemmas while retaining surface forms as attributes.

### Stage 4: Schema-First Entity, Relation & Provenance Extraction

* **Strict domain ontology:** Lock down node types, allowed predicates, and attribute schemas before extracting triples.  
* **Constrained extraction:** Extract `(subject, predicate, object)` triples against fixed schemas with mandatory source pointers (`manuscript_id`, `folio`, `line/verse_id`, `token_span`).  
* **Entity resolution:** Merge mentions, synonyms, and epithets of the same entity across verses into a single canonical node ID.

### Stage 5: Validation, Graph Storage & Querying

* **Automated consistency checks:** Enforce domain/range type validation and predicate allow-lists before ingestion.  
* **Graph storage:** Store in **Neo4j** (property graph for path traversals and graph algorithms) or **RDF/OWL** (for formal ontology reasoning and SPARQL).

---

## 2\. Structural Bottlenecks in Sanskrit Computational Linguistics

Standard English-centric text-to-graph pipelines degrade sharply on Sanskrit due to five structural properties:

1. **Non-Configurational Free Word Order vs. Case-Driven Semantics:** Word order is largely free (especially in metrical *mantras* and *shlokas*). Relations are encoded morphologically via **8 *vibhaktis***, **3 numbers**, **3 genders**, and **10 *lakaras***, requiring Paninian *karaka* dependency resolution rather than positional SVO heuristics.  
2. **Morphological Homonymy (Parse Explosion):** A single surface token often admits 8–16 valid morphological analyses before sentence context is applied. Sentence parsing must be framed as constraint satisfaction over a *k*\-partite graph to avoid combinatorial explosion of spurious triples.  
3. **Nested *Samasa* (Compounds):** Multi-word compounds (*tatpurusha*, *karmadharaya*, *bahuvrihi*, *dvandva*) compress full predications into single tokens and must be decomposed into internal triples prior to graph projection.  
4. **Discourse Ellipsis (*Anuvritti* & Zero-Anaphora):** Subjects or predicates introduced in one verse are routinely carried forward implicitly across subsequent verses in Upanishadic dialogues, *sutras*, and clinical treatises.  
5. **Diachronic Drift (Vedic vs. Classical Sanskrit):** Vedic texts feature archaic subjunctive moods (*let*), separable preverbs (*upasargas*), and pitch accents (*udatta*, *anudatta*, *svarita*) that disambiguate compound types.

---

## 3\. Open-Source Libraries & Machine-Readable Corpora

### Core Open-Source Sanskrit NLP Tools

| Tool / Library | Role & Capabilities | Notes |
| :---- | :---- | :---- |
| **Vidyut** (`ambuda-org/vidyut`) | Rust-core toolkit with Python/WASM bindings: `vidyut.lipi` (transliteration), `vidyut.kosha` (lexical/morphological lookup), `vidyut.prakriya` (Paninian derivation), `vidyut.cheda` & `vidyut.sandhi` (segmentation). | Fast and deterministic; ideal for normalization, segmentation, and Paninian lookup. |
| **Samsaadhanii** & **`sanskrit_parser`** | Paninian constraint-based *karaka* dependency parsers modeling sentence resolution over *k*\-partite morphological graphs. | Resolves clause-level *karaka* roles; may require ranking rules when semantic parses tie. |
| **Indic NLP Library** & **`indic-transliteration` / Aksharamukha** | Script normalization, tokenization, and conversion across Brahmic scripts and Roman schemes (IAST, SLP1, WX, ITRANS). | Use **SLP1** internally for 1-to-1 ASCII-phoneme alignment. |
| **Cologne Digital Sanskrit Lexicon (CDSL)** & **Amarakosha** | Machine-readable Monier-Williams, Apte, and Grassmann dictionaries plus Vaisheshika-linked thesaurus datasets. | Essential for lexical grounding and synonym resolution. |

### Vetted Machine-Readable Corpora (Skip Raw OCR)

* **Digital Corpus of Sanskrit (DCS) \+ `PyDCS`:** Over 650,000 manually *sandhi*\-split, lemmatized, and morphologically tagged sentences across Vedas, Principal Upanishads, and classical Sanskrit (including *Charaka* and *Sushruta Samhitas*).  
* **GRETIL & SARIT:** Scholarly UTF-8 and TEI-XML editions with hierarchical section/verse IDs and *pada* markers.  
* **VedaWeb (University of Cologne):** Deeply annotated *Rigveda* corpus with *Samhitapatha*, *Padapatha*, morphological tags, metrical analysis, and REST API/TEI exports.  
* **NIIMH / CCRAS Digital E-Texts & e-Nighantu:** Searchable digital editions of the *Brihat-Trayi*, *Laghu-Trayi*, and Ayurvedic *Nighantus* with botanical mappings.

---

## 4\. Architectural Options for High-Precision Triple Extraction

### Option A: Pre-Annotated Corpus \+ *Karaka* Rule Engine (Highest Precision)

* **Best for:** Texts curated in **DCS** or **VedaWeb**.  
* **Pipeline:** Query verified morphological annotations via `PyDCS` → group tokens by clause → identify finite verbs (*tinanta*) and participles (*kridanta*) as predicates → map *vibhakti* arguments (*Prathama* → Agent/Identity, *Dvitiya* → Object, *Tritiya* → Instrument, *Panchami* → Origin, *Shashthi* → Part-of/Attribute, *Saptami* → Context) → ground lemmas in CDSL/Amarakosha → validate against schema before Neo4j/RDF ingestion.

### Option B: Paninian Computational Pipeline for Unannotated TEI-XML

* **Best for:** Clean UTF-8 / TEI-XML editions in **GRETIL** or **SARIT** not yet covered in DCS.  
* **Pipeline:** Parse TEI-XML structure (`Text:Section:Verse`) → convert to SLP1 via `vidyut.lipi` → segment *sandhi* and compounds with `vidyut.cheda` \+ `vidyut.prakriya` → resolve sentence *karaka* trees via *Samsaadhanii* / `sanskrit_parser` → decompose *samasas* → emit validated JSONL triples.

### Option C: Neuro-Symbolic Ontology-Constrained Extraction

* **Best for:** Upanishadic dialogues, *anuvritti* chains, and complex clinical/philosophical prose.  
* **Pipeline:** Run `vidyut` (or DCS) first to lock a deterministic morphological and dictionary-gloss table per verse → feed the verse \+ verified token table into a zero-temperature schema-constrained extractor (strict YAML/JSON ontology) → enforce a **lemma-grounding gate** requiring every extracted subject/object lemma to match the verse's verified token table or registered ontology alias.

### The Four-Boundary Verification Model

1. **Boundary 1 (`Text -> URI + SLP1`):** Immutable hierarchical URIs (`corpus:text:chapter:verse:pada:token_idx`) and canonical SLP1 encoding.  
2. **Boundary 2 (`Tokens -> Disambiguated Parse`):** Single resolved `(lemma, POS, vibhakti, vacana, linga, lakara, head, karaka_role)` tuple per token.  
3. **Boundary 3 (`Parse -> Typed Staged Triples`):** Classify every triple by epistemic assertion type (`ASSERTED_ACTION`, `DOCTRINAL_IDENTITY`, `ATTRIBUTIVE_GENITIVE`, `COMPOUND_INTERNAL`, `ANAPHORIC_CARRIED`).  
4. **Boundary 4 (`Staged Triples -> Verified KG`):** Resolve canonical entity IDs and enforce domain/range schema constraints before transactional graph writes.

---

## 5\. Focusing on Ayurveda: Domain Semantics, Existing Graphs & Strategy

### Why Ayurveda Fits Deterministic Graphs

Classical Ayurvedic texts (*Charaka Samhita*, *Sushruta Samhita*, *Ashtanga Hridaya*, *Bhavaprakasha Nighantu*) follow structured clinical and pharmacological templates:

* **Dravyaguna Grids:** Substances (*Dravya*) map cleanly onto *Rasa* (6 tastes), *Guna* (20 qualities), *Virya* (potency), *Vipaka* (post-digestive effect), *Dosha-karma* (*Vata/Pitta/Kapha* pacification or aggravation), and *Rogaghnata* (indicated diseases).  
* **Nidana–Chikitsa Chains:** `Etiology (Nidana) -> Pathogenesis (Samprapti) -> Symptom (Lakshana) -> Formulation/Procedure (Yoga / Panchakarma) -> Vehicle (Anupana) + Contraindication (Apathya)`.  
* **Nighantu Synonym Registries:** *Nighantus* provide built-in synonym (*paryaya*) tables for entity resolution.

### Existing Open Ayurvedic Knowledge Graphs & Datasets

1. **GRAYU (NCBS — CC BY 4.0):** Neo4j knowledge graph with **157,010 nodes and 1,520,687 edges** linking **1,039 formulations**, **12,743 medicinal plants**, **129,542 phytochemicals**, and **13,480 diseases** mapped to **MeSH** and **DOID**.  
2. **Āyurjñānam (IIT Kanpur):** Neo4j ontology and Sanskrit semantic annotation framework built on *Bhāvaprakāśanighaṇṭu* (*Dhānyavarga*), defining **25 Ayurvedic entity types** and **29 relationship types** anchored directly to Sanskrit *shlokas*.  
3. **IMPPAT 3.0 (IMSc):** Manually curated batch edge tables covering **4,154 plants**, **18,314 phytochemicals**, **1,576 formulations**, **1,544 therapeutic uses**, **10,847 formulation–plant edges**, **8,506 formulation–therapeutic use edges**, and **38,842 phytochemical–protein target associations**.

### Recommended Build Strategy for an Ayurvedic Knowledge Graph

1. **Bootstrap the base graph** using **IMPPAT 3.0** batch tables and **GRAYU**'s schema (plants, formulations, phytochemicals, MeSH/DOID mappings).  
2. **Adopt Āyurjñānam's 25-entity / 29-relation ontology** (extended with *Nidana*, *Samprapti*, *Anupana*, *Matra*, and *Pathya/Apathya*) as your Sanskrit extraction schema.  
3. **Run deterministic `vidyut` / DCS triple extraction** over targeted chapters of *Charaka Samhita*, *Ashtanga Hridaya*, and *Bhāvaprakāśanighaṇṭu* to attach **verse-level Sanskrit provenance, *Rasa-Guna-Virya-Vipaka*, *Dosha/Dhatu* dynamics, and clinical administration context** onto canonical graph nodes.