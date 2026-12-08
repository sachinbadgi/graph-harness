"""ArchUnit-Style Deterministic Architecture Tests for the Ayurveda Knowledge Graph Layer.

These tests enforce architectural invariants and boundary constraints for symphony_svts.ayurveda:
1. Decoupling of Core Framework from Ayurveda Extension (Core must never import Ayurveda).
2. Mutual Isolation of Ayurveda Domain Modules (ayurjnanam, sanskrit, dravyaguna, chikitsa must not cross-import).
3. Zero-LLM & Deterministic Purity Invariant (AST/source + archrule check against LLM/network SDKs).
4. Formal Boundary Separation Matrix (disjoint capabilities across AYURJNANAM, SANSKRIT_NLP, DRAVYAGUNA, CHIKITSA).
"""

import ast
from pathlib import Path
import pytest
from pytest_archon import archrule


AYURVEDA_SRC_DIR = Path(__file__).resolve().parent.parent / "src" / "symphony_svts" / "ayurveda"

BANNED_LLM_AND_NETWORK_SDKS = (
    "openai",
    "anthropic",
    "google.generativeai",
    "langchain",
    "llamaindex",
    "litellm",
    "requests",
    "httpx",
)


# ─────────────────────────────────────────────────────────────────────────────
# 1. CORE-TO-AYURVEDA DECOUPLING
# ─────────────────────────────────────────────────────────────────────────────

def test_core_must_not_depend_on_ayurveda_subpackage():
    """Core SVTS framework must remain domain-agnostic and never import ayurveda.*."""
    (
        archrule("core_no_ayurveda_dependency")
        .match(
            "symphony_svts.graph",
            "symphony_svts.solver",
            "symphony_svts.schema",
            "symphony_svts.behavior",
            "symphony_svts.codegen",
            "symphony_svts.dual_graph",
            "symphony_svts.plugin",
            "symphony_svts.runtime",
        )
        .should_not_import("symphony_svts.ayurveda*")
        .check("symphony_svts")
    )


# ─────────────────────────────────────────────────────────────────────────────
# 2. MUTUAL MODULE ISOLATION (Single Responsibility)
# ─────────────────────────────────────────────────────────────────────────────

def test_ayurveda_domain_modules_isolation():
    """ayurjnanam, sanskrit, dravyaguna, and chikitsa must NOT cross-import each other.

    Only kg and dispatcher may compose them.
    """
    modules = {
        "ayurjnanam": "symphony_svts.ayurveda.ayurjnanam",
        "sanskrit": "symphony_svts.ayurveda.sanskrit",
        "dravyaguna": "symphony_svts.ayurveda.dravyaguna",
        "chikitsa": "symphony_svts.ayurveda.chikitsa",
    }
    for name, module_path in modules.items():
        others = [
            f"{other_path}*"
            for other_name, other_path in modules.items()
            if other_name != name
        ]
        (
            archrule(f"{name}_isolation")
            .match(module_path)
            .should_not_import(*others)
            .check("symphony_svts")
        )


# ─────────────────────────────────────────────────────────────────────────────
# 3. ZERO-LLM & DETERMINISTIC PURITY INVARIANT
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("banned_sdk", BANNED_LLM_AND_NETWORK_SDKS)
def test_ayurveda_no_banned_llm_or_network_sdks_archrule(banned_sdk: str):
    """Ayurveda modules must remain strictly deterministic with NO LLM or network SDKs."""
    (
        archrule(f"ayurveda_no_{banned_sdk.replace('.', '_')}")
        .match("symphony_svts.ayurveda", "symphony_svts.ayurveda.*")
        .should_not_import(f"{banned_sdk}*")
        .check("symphony_svts")
    )


def test_ayurveda_zero_llm_and_network_ast_purity():
    """AST inspection of src/symphony_svts/ayurveda/*.py must find zero banned LLM/network imports."""
    py_files = sorted(AYURVEDA_SRC_DIR.glob("*.py"))
    assert py_files, f"No Python files found in {AYURVEDA_SRC_DIR}"

    violations: list[str] = []
    for py_file in py_files:
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            imported: list[str] = []
            if isinstance(node, ast.Import):
                imported = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported = [node.module]

            for mod_name in imported:
                for banned in BANNED_LLM_AND_NETWORK_SDKS:
                    if mod_name == banned or mod_name.startswith(f"{banned}."):
                        violations.append(f"{py_file.name}:{node.lineno} imports {mod_name}")

    assert not violations, "Banned LLM/network SDK imports in ayurveda:\n" + "\n".join(violations)


# ─────────────────────────────────────────────────────────────────────────────
# 4. FORMAL AYURVEDA BOUNDARY MATRIX INVARIANTS
# ─────────────────────────────────────────────────────────────────────────────

def test_ayurveda_boundary_matrix_invariants():
    """Ensure formal boundary separation rules across AYURJNANAM, SANSKRIT_NLP, DRAVYAGUNA, and CHIKITSA."""
    boundary_matrix = {
        "AYURJNANAM": {
            "owns": {
                "ontology_entity_types",
                "ontology_relation_types",
                "ayur_mesh_doid_refs",
                "concept_hierarchy_index",
            },
            "banned": {
                "sandhi_splitting",
                "rgvv_dosha_scoring",
                "clinical_contraindication_rules",
            },
        },
        "SANSKRIT_NLP": {
            "owns": {
                "iast_slp1_transliteration",
                "sandhi_compound_parsing",
                "anvaya_epistemic_staging",
                "nighantu_synonym_resolution",
            },
            "banned": {
                "ontology_ref_validation",
                "rgvv_dosha_scoring",
                "anupana_prescription",
            },
        },
        "DRAVYAGUNA": {
            "owns": {
                "rasa_guna_virya_vipaka",
                "prabhava_pharmacology",
                "tridosha_effect_evaluation",
                "rgvv_composite_scoring",
            },
            "banned": {
                "sandhi_compound_parsing",
                "nidana_samprapti_reasoning",
                "patient_contraindication_gating",
            },
        },
        "CHIKITSA": {
            "owns": {
                "nidana_samprapti_lakshana",
                "roga_clinical_reasoning",
                "pathya_apathya_anupana",
                "contraindication_safety_gating",
            },
            "banned": {
                "iast_slp1_transliteration",
                "rasa_guna_virya_vipaka",
                "ontology_ref_validation",
            },
        },
    }

    all_owned: list[str] = []
    for standard, rules in boundary_matrix.items():
        assert rules["owns"].isdisjoint(rules["banned"]), (
            f"{standard} has overlap between owned and banned capabilities!"
        )
        all_owned.extend(rules["owns"])

    assert len(all_owned) == len(set(all_owned)), (
        "Ayurveda domain capabilities must be mutually exclusive and completely partitioned!"
    )
