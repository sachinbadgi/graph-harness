"""Tests for zero-LLM deterministic runtime contract auditing in SYMPHONY-SVTS."""

from pathlib import Path

from symphony_svts.runtime_audit import (
    audit_dict_contract,
    audit_enum_literals,
    audit_kwarg_calls,
    audit_python_runtime_hygiene,
)


def test_detects_swallowed_exception_and_undefined_logger(tmp_path: Path):
    bad = tmp_path / "bad_mod.py"
    bad.write_text(
        "def f():\n"
        "    try:\n"
        "        return 1\n"
        "    except Exception as exc:\n"
        "        logger.warning('fail: %s', exc)\n"
        "def g():\n"
        "    try:\n"
        "        return 2\n"
        "    except Exception:\n"
        "        return {}\n"
        "def h():\n"
        "    try:\n"
        "        return 3\n"
        "    except Exception:\n"
        "        pass\n",
        encoding="utf-8",
    )
    findings = audit_python_runtime_hygiene([bad])
    kinds = {f["kind"] for f in findings}
    assert "undefined_logger" in kinds
    assert "swallowed_exception" in kinds
    assert len([f for f in findings if f["kind"] == "swallowed_exception"]) == 2


def test_clean_logged_or_reraised_exception_passes(tmp_path: Path):
    good = tmp_path / "good_mod.py"
    good.write_text(
        "import logging\n"
        "logger = logging.getLogger(__name__)\n"
        "def f():\n"
        "    try:\n"
        "        return 1\n"
        "    except ValueError as exc:\n"
        "        logger.warning('bad: %s', exc)\n"
        "        return 0\n"
        "def g():\n"
        "    try:\n"
        "        return 2\n"
        "    except RuntimeError:\n"
        "        raise\n",
        encoding="utf-8",
    )
    assert audit_python_runtime_hygiene([good]) == []


def test_detects_dead_db_enum_literal_comparison():
    src = (
        'def classify(rule):\n'
        '    if rule.scoring_type in ("malefic", "penalty"):\n'
        '        return -1\n'
        '    if rule.scoring_type == "fixed":\n'
        '        return 0\n'
    )
    findings = audit_enum_literals(src, {"scoring_type": {"penalty", "boost", "neutral"}})
    dead = {f["literal"] for f in findings}
    assert dead == {"malefic", "fixed"}


def test_detects_producer_consumer_dict_contract_mismatch():
    prod = (
        'def produce():\n'
        '    return {"rule_id": "R1", "activation_score": 2.0, "summary": "ok"}\n'
    )
    cons = (
        'def consume(p):\n'
        '    score = p.get("priority_score", 1.0)\n'
        '    planet = p.get("planet")\n'
        '    return score, planet\n'
    )
    mismatches = audit_dict_contract(prod, "produce", cons, "consume", param_name="p")
    assert set(mismatches["missing_from_producer"]) == {"priority_score", "planet"}


def test_detects_unknown_kwarg_silently_swallowed_by_kwargs():
    callee = (
        "def extract(natal_chart, enable_graha_phal_predictive_priority=False, **kwargs):\n"
        "    return enable_graha_phal_predictive_priority\n"
    )
    caller = (
        "def route(natal):\n"
        "    return extract(natal, enable_graha_phal_priority=True)\n"
    )
    findings = audit_kwarg_calls(callee, "extract", caller)
    assert len(findings) == 1
    assert findings[0]["unknown_kwarg"] == "enable_graha_phal_priority"
