#!/usr/bin/env python3
"""App-agnostic EoG-style Upstream Proposer for SYMPHONY-SVTS.

Reads how*.yaml, existing what*.yaml, openapi.json (if present), and coverage
reports from any --spec-dir, uses local Ollama (default: qwen4:35b-a3b-q4_K_M)
to propose edge-case what_eog_proposed.yaml bindings, repairs failures using
deterministic verifier feedback, and keeps only bindings that pass lint,
preserve 1.0 coverage, and pass live pytest-playwright E2E.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml

from symphony_svts.codegen import compile_spec

DEFAULT_MODEL = "qwen4:35b-a3b-q4_K_M"
DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_COV_GATES = (
    "binding_satisfaction",
    "how_node_coverage",
    "how_edge_coverage",
    "rbac_matrix_coverage",
    "auth_matrix_coverage",
    "state_matrix_coverage",
)


def _run(cmd: List[str], check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, text=True, capture_output=True, check=check)


def _load_yaml_files(spec_dir: Path, pattern: str) -> List[Dict[str, Any]]:
    docs: List[Dict[str, Any]] = []
    for path in sorted(spec_dir.glob(pattern)):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            docs.append(data)
    return docs


def _summarize_openapi(spec_dir: Path) -> Dict[str, Any]:
    openapi_path = spec_dir / "openapi.json"
    if not openapi_path.exists():
        return {}
    raw = json.loads(openapi_path.read_text(encoding="utf-8"))
    schemas = raw.get("components", {}).get("schemas", {})
    endpoints: Dict[str, Any] = {}
    for path, methods in (raw.get("paths") or {}).items():
        for method, meta in (methods or {}).items():
            if method.lower() not in ("get", "post", "put", "patch", "delete"):
                continue
            body_fields: Any = None
            rb = (meta.get("requestBody") or {}).get("content", {}).get("application/json", {}).get("schema", {})
            if "$ref" in rb:
                ref_name = rb["$ref"].rsplit("/", 1)[-1]
                body_fields = list((schemas.get(ref_name) or {}).get("properties", {}).keys())
            elif "properties" in rb:
                body_fields = list(rb["properties"].keys())
            endpoints[f"{method.upper()} {path}"] = {
                "body_fields": body_fields,
                "responses": sorted((meta.get("responses") or {}).keys()),
            }
    return endpoints


def _summarize_spec(spec_dir: Path) -> Tuple[Dict[str, Any], set[str], set[str], List[str]]:
    how_docs = _load_yaml_files(spec_dir, "how*.yaml")
    what_docs = _load_yaml_files(spec_dir, "what*.yaml")

    how_nodes: List[Dict[str, Any]] = []
    how_edges: List[List[str]] = []
    how_ids: set[str] = set()
    for doc in how_docs:
        for node in doc.get("nodes") or []:
            nid = node.get("id")
            if nid:
                how_ids.add(nid)
                how_nodes.append({
                    k: v
                    for k, v in node.items()
                    if k in ("id", "type", "route", "method", "endpoint", "allowed_roles", "role")
                })
        for edge in doc.get("edges") or []:
            how_edges.append([edge.get("source", ""), edge.get("target", ""), edge.get("relation", "")])

    existing_what_ids: set[str] = set()
    existing_bindings: List[Dict[str, Any]] = []
    plugins: List[str] = []
    for doc in what_docs:
        for p in doc.get("plugins") or []:
            if p not in plugins:
                plugins.append(p)
        for node in doc.get("nodes") or []:
            if node.get("id"):
                existing_what_ids.add(node["id"])
        for b in doc.get("bindings") or []:
            existing_bindings.append({
                "what_id": b.get("what_id"),
                "how_targets": b.get("how_targets"),
            })

    _spec, skeletons, _roles = compile_spec(str(spec_dir))
    motif_rank = {"pi": 0, "ip": 1, "2i": 2, "3p": 3, "2p": 4, "1p": 5}
    seen_paths: set[Tuple[str, ...]] = set()
    svts_skeletons: List[Dict[str, Any]] = []
    for sk in sorted(skeletons, key=lambda s: motif_rank.get(s.topology.value, 9)):
        key = tuple(sk.path)
        if key not in seen_paths:
            seen_paths.add(key)
            svts_skeletons.append({"topology": sk.topology.value, "how_targets": sk.path})
        if len(svts_skeletons) >= 25:
            break

    summary = {
        "how_nodes": how_nodes,
        "svts_skeletons": svts_skeletons,
        "openapi_endpoints": _summarize_openapi(spec_dir),
        "existing_binding_count": len(existing_bindings),
        "sample_existing_bindings": existing_bindings[:8],
    }
    return summary, how_ids, existing_what_ids, plugins


def _call_ollama(ollama_url: str, model: str, messages: List[Dict[str, str]], timeout: int = 600) -> Dict[str, Any]:
    payload = {
        "model": model,
        "messages": messages,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.2},
    }
    req = urllib.request.Request(
        ollama_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with _NO_PROXY_OPENER.open(req, timeout=timeout) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    return json.loads(body["message"]["content"])


def _build_initial_prompt(summary: Dict[str, Any], coverage: Dict[str, Any], max_proposals: int) -> str:
    return (
        f"Given this SYMPHONY-SVTS How graph, edges, and OpenAPI schema, propose up to {max_proposals} "
        "NEW edge-case What nodes and bindings that test boundary inputs, negative/error paths, or stronger payload assertions.\n\n"
        "STRICT RULES:\n"
        "1. Every `what_id` must be unique (prefixed `Rule_Eog_` or `Req_Eog_`) and declared in `nodes` with `type`: `Rule` or `Requirement`.\n"
        "2. Every `how_targets` MUST be either an exact `how_targets` list from `svts_skeletons` (prioritizing `pi`/`2i`/`ip`/`3p` multi-hop skeletons) OR a single `id` from `how_nodes` for atomic 400/403/404 checks. NEVER invent arbitrary multi-node paths.\n"
        "3. `inputs` MUST be keyed by `how_target` ID and MUST use the exact field names from `how_nodes` / `openapi_endpoints` (e.g. `qty` vs `quantity`).\n"
        "4. `channel` must be `api` or `ui`; `policy` must be `any_how`.\n"
        "5. Each binding MUST include a strong `invariant` (`expect_status` + `assert_payload` or `expect_text`), never a bare `expect_status: 200` alone.\n"
        "6. Do NOT duplicate `sample_existing_bindings`.\n\n"
        "Return JSON with exact top-level keys:\n"
        '{"nodes": [{"id": "...", "type": "Rule"}], "bindings": [{"what_id": "...", "how_targets": ["..."], "channel": "api", "policy": "any_how", "inputs": {"<how_id>": {...}}, "invariant": {...}}]}\n\n'
        f"Coverage gaps: {json.dumps({k: coverage.get(k) for k in ('unbound_whats', 'rbac_gaps', 'auth_gaps', 'state_gaps', 'how_node_coverage', 'how_edge_coverage')})}\n\n"
        f"Spec summary:\n{json.dumps(summary, indent=2)}"
    )


def _sanitize_proposal(
    raw: Dict[str, Any], how_ids: set[str], existing_what_ids: set[str], domain: str, plugins: List[str]
) -> Dict[str, Any]:
    valid_bindings: List[Dict[str, Any]] = []
    valid_node_ids: set[str] = set()
    for b in raw.get("bindings") or []:
        wid = b.get("what_id")
        targets = b.get("how_targets") or []
        inv = b.get("invariant") or {}
        if not wid or wid in existing_what_ids:
            continue
        if not targets or not all(t in how_ids for t in targets):
            continue
        if not inv:
            continue
        valid_node_ids.add(wid)
        valid_bindings.append(b)

    nodes = [
        {"id": n["id"], "type": n.get("type") if n.get("type") in ("Requirement", "Rule") else "Rule"}
        for n in (raw.get("nodes") or [])
        if n.get("id") in valid_node_ids
    ]
    seen = {n["id"] for n in nodes}
    for wid in sorted(valid_node_ids):
        if wid not in seen:
            nodes.append({"id": wid, "type": "Rule"})

    spec: Dict[str, Any] = {"domain": domain}
    if plugins:
        spec["plugins"] = plugins
    spec["nodes"] = nodes
    spec["edges"] = []
    spec["bindings"] = valid_bindings
    return spec


def _wait_for_server(base_url: str, timeout_s: float = 10.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            _NO_PROXY_OPENER.open(base_url, timeout=1)
            return
        except Exception:
            time.sleep(0.1)
    raise RuntimeError(f"Server at {base_url} did not become ready within {timeout_s}s")


def _coverage_preserved(baseline: Dict[str, Any], candidate: Dict[str, Any]) -> bool:
    for gate in _COV_GATES:
        if baseline.get(gate) == 1.0 and candidate.get(gate, 0.0) < 1.0:
            return False
    return candidate.get("unbound_whats", []) == []


def verify_proposal(
    spec_dir: Path,
    proposal_spec: Dict[str, Any],
    python_exe: str,
    server_cmd: Optional[str],
    base_url: str,
    baseline_cov: Dict[str, Any],
) -> Dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="eog_verify_") as tmp:
        tmp_path = Path(tmp)
        tmp_spec = tmp_path / "spec"
        tmp_gen = tmp_path / "generated"
        shutil.copytree(spec_dir, tmp_spec)
        (tmp_spec / "what_eog_proposed.yaml").write_text(yaml.safe_dump(proposal_spec, sort_keys=False), encoding="utf-8")

        lint = _run([python_exe, "-m", "symphony_svts.tooling.cli", "lint", str(tmp_spec)], check=False)
        if lint.returncode != 0:
            return {"status": "lint_failed", "stdout": lint.stdout, "stderr": lint.stderr}

        cov_cmd = [python_exe, "-m", "symphony_svts.tooling.cli", "coverage", str(tmp_spec)]
        openapi = tmp_spec / "openapi.json"
        if openapi.exists():
            cov_cmd.extend(["--openapi", str(openapi)])
        cov = _run(cov_cmd, check=False)
        if cov.returncode != 0:
            return {"status": "coverage_failed", "stdout": cov.stdout, "stderr": cov.stderr}

        cov_json = json.loads(cov.stdout)
        cov_ok = _coverage_preserved(baseline_cov, cov_json)

        gen = _run([python_exe, "-m", "symphony_svts.tooling.cli", "generate", str(tmp_spec), "--out", str(tmp_gen)], check=False)
        if gen.returncode != 0:
            return {"status": "generate_failed", "stdout": gen.stdout, "stderr": gen.stderr, "coverage": cov_json}

        result: Dict[str, Any] = {
            "status": "generated" if cov_ok else "coverage_regressed",
            "coverage_preserved": cov_ok,
            "coverage": cov_json,
        }

        if server_cmd:
            srv = subprocess.Popen([python_exe, "-c", server_cmd], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                _wait_for_server(base_url)
                clean_env = {k: v for k, v in os.environ.items() if k.lower() not in ("http_proxy", "https_proxy", "all_proxy")}
                clean_env["NO_PROXY"] = "127.0.0.1,localhost"
                test_run = subprocess.run(
                    [python_exe, "-m", "pytest", str(tmp_gen), "--base-url", base_url, "-q"],
                    text=True,
                    capture_output=True,
                    check=False,
                    env=clean_env,
                )
                result["pytest_returncode"] = test_run.returncode
                result["pytest_output"] = (test_run.stdout + "\n" + test_run.stderr).strip()
                if test_run.returncode == 0 and cov_ok:
                    result["status"] = "e2e_passed"
                elif test_run.returncode != 0:
                    result["status"] = "e2e_failed"
            finally:
                srv.terminate()
                srv.wait(timeout=5)
        return result


def _filter_passing_bindings(
    spec_dir: Path,
    proposal_spec: Dict[str, Any],
    python_exe: str,
    server_cmd: Optional[str],
    base_url: str,
    baseline_cov: Dict[str, Any],
) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    accepted_bindings: List[Dict[str, Any]] = []
    quarantined_bindings: List[Dict[str, Any]] = []
    rejected: List[Dict[str, Any]] = []
    node_map = {n["id"]: n for n in proposal_spec.get("nodes") or []}

    for b in proposal_spec.get("bindings") or []:
        wid = b["what_id"]
        sub_spec = {
            **{k: v for k, v in proposal_spec.items() if k not in ("nodes", "bindings")},
            "nodes": [node_map.get(wid, {"id": wid, "type": "Rule"})],
            "bindings": [b],
        }
        res = verify_proposal(spec_dir, sub_spec, python_exe, server_cmd, base_url, baseline_cov)
        if res["status"] in ("e2e_passed", "generated"):
            accepted_bindings.append(b)
        elif res["status"] == "e2e_failed" and res.get("coverage_preserved"):
            quarantined_bindings.append(b)
            rejected.append({"what_id": wid, "status": "quarantined_e2e_failed"})
        else:
            rejected.append({"what_id": wid, "status": res["status"]})

    base_meta = {k: v for k, v in proposal_spec.items() if k not in ("nodes", "bindings")}
    final_spec = {
        **base_meta,
        "nodes": [node_map.get(b["what_id"], {"id": b["what_id"], "type": "Rule"}) for b in accepted_bindings],
        "bindings": accepted_bindings,
    }
    quarantine_spec = {
        **base_meta,
        "nodes": [node_map.get(b["what_id"], {"id": b["what_id"], "type": "Rule"}) for b in quarantined_bindings],
        "bindings": quarantined_bindings,
    }
    if accepted_bindings:
        final_outcome = verify_proposal(spec_dir, final_spec, python_exe, server_cmd, base_url, baseline_cov)
    else:
        final_outcome = {"status": "all_rejected"}
    final_outcome["rejected_bindings"] = rejected
    return final_spec, quarantine_spec, final_outcome


def main() -> int:
    parser = argparse.ArgumentParser(description="App-agnostic EoG upstream proposer using local Ollama.")
    parser.add_argument("--spec-dir", required=True, help="Path to spec directory (e.g. examples/shopping)")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--ollama-url", default=DEFAULT_OLLAMA_URL)
    parser.add_argument("--max-proposals", type=int, default=5)
    parser.add_argument("--max-repairs", type=int, default=1)
    parser.add_argument("--server-cmd", default=None, help="Python -c snippet to launch live app for E2E verification")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--out-yaml", default=None, help="Where to save validated what_eog_proposed.yaml")
    args = parser.parse_args()

    spec_dir = Path(args.spec_dir).resolve()
    python_exe = sys.executable

    cov_cmd = [python_exe, "-m", "symphony_svts.tooling.cli", "coverage", str(spec_dir)]
    openapi = spec_dir / "openapi.json"
    if openapi.exists():
        cov_cmd.extend(["--openapi", str(openapi)])
    baseline_cov = json.loads(_run(cov_cmd).stdout)

    summary, how_ids, existing_what_ids, plugins = _summarize_spec(spec_dir)
    messages = [
        {
            "role": "system",
            "content": (
                "You are an adversarial QA specification Proposer for SYMPHONY-SVTS. "
                "Respond ONLY with valid JSON matching the requested schema. No markdown fences."
            ),
        },
        {"role": "user", "content": _build_initial_prompt(summary, baseline_cov, args.max_proposals)},
    ]

    proposal: Dict[str, Any] = {}
    outcome: Dict[str, Any] = {}
    for attempt in range(args.max_repairs + 1):
        raw = _call_ollama(args.ollama_url, args.model, messages)
        proposal = _sanitize_proposal(raw, how_ids, existing_what_ids, domain=f"{spec_dir.name}EogProposed", plugins=plugins)
        if not proposal["bindings"]:
            print(json.dumps({"status": "no_valid_proposals", "attempt": attempt, "raw": raw}, indent=2))
            return 1

        outcome = verify_proposal(spec_dir, proposal, python_exe, args.server_cmd, args.base_url, baseline_cov)
        if outcome["status"] in ("e2e_passed", "generated"):
            break

        if attempt < args.max_repairs:
            cov_info = outcome.get("coverage") or {}
            feedback = {
                "status": outcome["status"],
                "unsatisfied_bindings": cov_info.get("unsatisfied_bindings"),
                "uncovered_how_edges": cov_info.get("uncovered_how_edges"),
                "rbac_gaps": cov_info.get("rbac_gaps"),
                "pytest_failures": (outcome.get("pytest_output") or "")[-2500:],
            }
            messages.append({"role": "assistant", "content": json.dumps(raw)})
            messages.append({
                "role": "user",
                "content": (
                    "Deterministic verification failed. Fix or drop the failing bindings based on this feedback and return the corrected JSON:\n"
                    f"{json.dumps(feedback, indent=2)}"
                ),
            })

    quarantine_spec: Dict[str, Any] = {}
    if outcome.get("status") not in ("e2e_passed", "generated") and proposal.get("bindings"):
        proposal, quarantine_spec, outcome = _filter_passing_bindings(spec_dir, proposal, python_exe, args.server_cmd, args.base_url, baseline_cov)

    out_path = Path(args.out_yaml) if args.out_yaml else Path("build/eog_proposals") / spec_dir.name / "what_eog_proposed.yaml"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(yaml.safe_dump(proposal, sort_keys=False), encoding="utf-8")
    if quarantine_spec.get("bindings"):
        q_path = out_path.with_name("what_eog_quarantined.yaml")
        q_path.write_text(yaml.safe_dump(quarantine_spec, sort_keys=False), encoding="utf-8")
        outcome["quarantined_path"] = str(q_path)

    print(json.dumps({"proposal_path": str(out_path), "proposed_bindings": len(proposal.get("bindings") or []), **outcome}, indent=2))
    return 0 if outcome.get("status") in ("generated", "e2e_passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
