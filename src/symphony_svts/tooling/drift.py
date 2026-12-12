"""Developer tooling: OpenAPI contract drift and schema-boundary detector."""

import re
from typing import Any, Dict, List, Tuple

from symphony_svts.dual_graph import API_TYPES
from symphony_svts.schema import DomainSpec, detect_openapi_drift


def _resolve_schema(schema: Dict[str, Any], openapi: Dict[str, Any]) -> Dict[str, Any]:
    if isinstance(schema.get("$ref"), str) and schema["$ref"].startswith("#/"):
        cur: Any = openapi
        for part in schema["$ref"][2:].split("/"):
            cur = cur.get(part, {}) if isinstance(cur, dict) else {}
        return cur if isinstance(cur, dict) else {}
    return schema


def detect_schema_boundary_gaps(spec: DomainSpec, openapi: Dict[str, Any]) -> Dict[str, Any]:
    """Checks OpenAPI error codes and per-field request-schema boundaries against How/What specs."""
    ep_statuses: Dict[Tuple[str, str], set] = {}
    neg_payloads: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    asserted_fields: Dict[Tuple[str, str], set] = {}
    nodes_by_id = {n["id"]: n for n in spec.nodes}
    for n in spec.nodes:
        if n.get("type") in (API_TYPES | {"BatchJobState"}) and n.get("endpoint"):
            key = (n["endpoint"], n.get("method", "get").lower())
            if isinstance(n.get("assert_payload"), dict):
                asserted_fields.setdefault(key, set()).update(k.split(".")[0] for k in n["assert_payload"])
            st = n.get("expect_status")
            if st is not None:
                ep_statuses.setdefault(key, set()).add(int(st))
                if int(st) in (400, 422):
                    neg_payloads.setdefault(key, []).append(n.get("data") or {})
    for src in [*spec.edges, *[b.model_dump() for b in spec.bindings]]:
        inv = src.get("invariant") or {}
        w = nodes_by_id.get(src.get("what_id"), {}) if "what_id" in src else {}
        fail_st = (w.get("on_fail") or {}).get("expect_status") if w.get("type") == "Rule" else None
        ap = inv.get("assert_payload") if isinstance(inv.get("assert_payload"), dict) else {}
        for tid in ([src.get("target")] if "target" in src else src.get("how_targets", [])):
            t = nodes_by_id.get(tid, {})
            if not t.get("endpoint"):
                continue
            key = (t["endpoint"], t.get("method", "get").lower())
            if ap:
                asserted_fields.setdefault(key, set()).update(k.split(".")[0] for k in ap)
            for st in (inv.get("expect_status"), fail_st):
                if st is not None:
                    ep_statuses.setdefault(key, set()).add(int(st))
                    if int(st) in (400, 422):
                        neg_payloads.setdefault(key, []).append(t.get("data") or {})
            if int(fail_st or 0) in (400, 422) and w.get("field"):
                op, c = w.get("op"), w.get("constraint")
                num_c = float(c) if isinstance(c, (int, float)) else None
                bad = w["invalid"] if "invalid" in w else ("__invalid__" if op in ("in", "not_in") else ((num_c - 0.01 if num_c is not None else -0.01) if op in (">=", ">") else ((num_c + 0.01 if num_c is not None else 999999.0) if op in ("<=", "<") else "")))
                neg_payloads.setdefault(key, []).append({w["field"]: bad})
    ui_nodes = [n for n in spec.nodes if n.get("type") in ("ScreenState", "ViewState", "ModalState")]
    ui_labels = {"".join(ch for ch in str(txt).lower() if ch.isalnum()) for n in ui_nodes for txt in [*(n.get("aria_snapshot") or "").splitlines(), *(v for f in (n.get("form") or {}).get("fields", []) for v in (f.get("label", ""), f.get("name", "")))]}
    missing_codes, missing_bounds, missing_ui, missing_resp = [], [], [], []
    total_checks = 0
    for path, methods in (openapi.get("paths") or {}).items():
        for method, op in (methods or {}).items():
            key = (path, method.lower())
            rx = re.compile(re.sub(r"\{[^}]+\}", "[^/]+", path)) if "{" in path else None
            cov = set().union(*(v for (ep, m), v in ep_statuses.items() if m == key[1] and (ep == path or (rx and rx.fullmatch(ep))))) if ep_statuses else set()
            negs = [d for (ep, m), ds in neg_payloads.items() if m == key[1] and (ep == path or (rx and rx.fullmatch(ep))) for d in ds]
            af = set().union(*(v for (ep, m), v in asserted_fields.items() if m == key[1] and (ep == path or (rx and rx.fullmatch(ep))))) if asserted_fields else set()
            for code, resp_obj in (op.get("responses") or {}).items():
                if str(code).isdigit() and int(code) >= 400:
                    total_checks += 1
                    if int(code) not in cov:
                        missing_codes.append({"endpoint": path, "method": key[1], "status": int(code)})
                elif str(code).isdigit() and 200 <= int(code) < 300:
                    rs = _resolve_schema(((resp_obj or {}).get("content") or {}).get("application/json", {}).get("schema") or {}, openapi)
                    for rprop in (rs.get("properties") or {}):
                        total_checks += 1
                        if rprop not in af:
                            missing_resp.append({"endpoint": path, "method": key[1], "field": rprop, "rule": "response_field"})
            sch = _resolve_schema(((op.get("requestBody") or {}).get("content") or {}).get("application/json", {}).get("schema") or {}, openapi)
            for req_f in sch.get("required") or []:
                total_checks += 1
                if not any(d.get(req_f) in (None, "") for d in negs):
                    missing_bounds.append({"endpoint": path, "method": key[1], "field": req_f, "rule": "required"})
            for prop, ps in (sch.get("properties") or {}).items():
                ps = _resolve_schema(ps, openapi)
                if "minimum" in ps or "exclusiveMinimum" in ps:
                    total_checks += 1
                    if not any(isinstance(d.get(prop), (int, float)) and (("minimum" in ps and d[prop] < ps["minimum"]) or ("exclusiveMinimum" in ps and d[prop] <= ps["exclusiveMinimum"])) for d in negs):
                        missing_bounds.append({"endpoint": path, "method": key[1], "field": prop, "rule": "minimum"})
                if "enum" in ps:
                    total_checks += 1
                    if not any(prop in d and d[prop] not in ps["enum"] for d in negs):
                        missing_bounds.append({"endpoint": path, "method": key[1], "field": prop, "rule": "enum"})
                norm_p = "".join(ch for ch in prop.lower() if ch.isalnum())
                if ui_nodes and not any(norm_p in lbl for lbl in ui_labels):
                    missing_ui.append({"endpoint": path, "method": key[1], "field": prop, "rule": "ui_parity"})
    gap_cnt = len(missing_codes) + len(missing_bounds) + len(missing_resp)
    return {"missing_error_codes": missing_codes, "missing_schema_boundaries": missing_bounds, "missing_ui_fields": missing_ui, "missing_response_fields": missing_resp, "total_contract_checks": total_checks, "covered_contract_checks": max(0, total_checks - gap_cnt), "has_gaps": bool(gap_cnt or missing_ui)}


def detect_outbound_contract_drift(spec: DomainSpec, external_openapi: Dict[str, Any]) -> Dict[str, Any]:
    """Validates ExternalService and deferred endpoint outbound payloads against an external provider OpenAPI spec."""
    paths: Dict[str, Dict[str, Any]] = external_openapi.get("paths", {})
    missing_paths: List[str] = []
    payload_gaps: List[Dict[str, Any]] = []
    for n in spec.nodes:
        if n.get("type") != "ExternalService" and not n.get("deferred"):
            continue
        ep = n.get("url") or n.get("intercept_url") or n.get("endpoint") or ""
        if not ep or "*" in ep:
            continue
        method = str(n.get("method", "post")).lower()
        if ep not in paths or method not in {k.lower() for k in paths[ep]}:
            missing_paths.append(ep)
            continue
        op = next((v for k, v in paths[ep].items() if k.lower() == method), {})
        sch = _resolve_schema(((op.get("requestBody") or {}).get("content") or {}).get("application/json", {}).get("schema") or {}, external_openapi)
        data = n.get("data") if isinstance(n.get("data"), dict) else {}
        for req_f in sch.get("required") or []:
            if req_f not in data:
                payload_gaps.append({"node": n["id"], "endpoint": ep, "field": req_f, "rule": "required"})
        for prop, ps in (sch.get("properties") or {}).items():
            ps = _resolve_schema(ps, external_openapi)
            if "enum" in ps and prop in data and data[prop] not in ps["enum"]:
                payload_gaps.append({"node": n["id"], "endpoint": ep, "field": prop, "rule": "enum", "value": data[prop]})
    return {"has_outbound_drift": bool(missing_paths or payload_gaps), "missing_external_paths": sorted(set(missing_paths)), "outbound_payload_gaps": payload_gaps}


from symphony_svts.reverse.bridge import detect_ast_drift

__all__ = ["detect_ast_drift", "detect_openapi_drift", "detect_outbound_contract_drift", "detect_schema_boundary_gaps"]
