"""Developer tooling: OpenAPI contract drift and schema-boundary detector."""

from typing import Any, Dict, List, Tuple

from symphony_svts.schema import DomainSpec, detect_openapi_drift


def _resolve_schema(schema: Dict[str, Any], openapi: Dict[str, Any]) -> Dict[str, Any]:
    ref = schema.get("$ref")
    if isinstance(ref, str) and ref.startswith("#/"):
        cur: Any = openapi
        for part in ref[2:].split("/"):
            cur = cur.get(part, {}) if isinstance(cur, dict) else {}
        return cur if isinstance(cur, dict) else {}
    return schema


def detect_schema_boundary_gaps(spec: DomainSpec, openapi: Dict[str, Any]) -> Dict[str, Any]:
    """Checks OpenAPI error codes and per-field request-schema boundaries against How/What specs."""
    ep_statuses: Dict[Tuple[str, str], set] = {}
    neg_payloads: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    nodes_by_id = {n["id"]: n for n in spec.nodes}
    for n in spec.nodes:
        if n.get("type") in ("Endpoint", "ApiEndpointState") and n.get("endpoint"):
            key = (n["endpoint"], n.get("method", "get").lower())
            st = n.get("expect_status")
            if st is not None:
                ep_statuses.setdefault(key, set()).add(int(st))
                if int(st) in (400, 422):
                    neg_payloads.setdefault(key, []).append(n.get("data") or {})
    for src in [*spec.edges, *[b.model_dump() for b in spec.bindings]]:
        st = (src.get("invariant") or {}).get("expect_status")
        if st is None:
            continue
        for tid in ([src.get("target")] if "target" in src else src.get("how_targets", [])):
            t = nodes_by_id.get(tid, {})
            if t.get("endpoint"):
                key = (t["endpoint"], t.get("method", "get").lower())
                ep_statuses.setdefault(key, set()).add(int(st))
                if int(st) in (400, 422):
                    neg_payloads.setdefault(key, []).append(t.get("data") or {})
    ui_nodes = [n for n in spec.nodes if n.get("type") in ("ScreenState", "ViewState", "ModalState")]
    ui_labels = {
        "".join(ch for ch in str(txt).lower() if ch.isalnum())
        for n in ui_nodes
        for txt in [*(n.get("aria_snapshot") or "").splitlines(), *(f.get("label", "") for f in (n.get("form") or {}).get("fields", []))]
    }
    missing_codes, missing_bounds, missing_ui = [], [], []
    for path, methods in (openapi.get("paths") or {}).items():
        for method, op in (methods or {}).items():
            key = (path, method.lower())
            cov, negs = ep_statuses.get(key, set()), neg_payloads.get(key, [])
            for code in (op.get("responses") or {}):
                if str(code).isdigit() and int(code) >= 400 and int(code) not in cov:
                    missing_codes.append({"endpoint": path, "method": key[1], "status": int(code)})
            raw_s = ((op.get("requestBody") or {}).get("content") or {}).get("application/json", {}).get("schema") or {}
            sch = _resolve_schema(raw_s, openapi)
            for req_f in sch.get("required") or []:
                if not any(d.get(req_f) in (None, "") for d in negs):
                    missing_bounds.append({"endpoint": path, "method": key[1], "field": req_f, "rule": "required"})
            for prop, ps in (sch.get("properties") or {}).items():
                ps = _resolve_schema(ps, openapi)
                if ("minimum" in ps or "exclusiveMinimum" in ps) and not any(
                    isinstance(d.get(prop), (int, float))
                    and (("minimum" in ps and d[prop] < ps["minimum"]) or ("exclusiveMinimum" in ps and d[prop] <= ps["exclusiveMinimum"]))
                    for d in negs
                ):
                    missing_bounds.append({"endpoint": path, "method": key[1], "field": prop, "rule": "minimum"})
                if "enum" in ps and not any(prop in d and d[prop] not in ps["enum"] for d in negs):
                    missing_bounds.append({"endpoint": path, "method": key[1], "field": prop, "rule": "enum"})
                norm_p = "".join(ch for ch in prop.lower() if ch.isalnum())
                if ui_nodes and not any(norm_p in lbl for lbl in ui_labels):
                    missing_ui.append({"endpoint": path, "method": key[1], "field": prop, "rule": "ui_parity"})
    return {"missing_error_codes": missing_codes, "missing_schema_boundaries": missing_bounds, "missing_ui_fields": missing_ui, "has_gaps": bool(missing_codes or missing_bounds or missing_ui)}


__all__ = ["detect_openapi_drift", "detect_schema_boundary_gaps"]
