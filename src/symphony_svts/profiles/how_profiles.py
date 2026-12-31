"""Default composable How-graph profiles, parameterized inputs, and readback specs."""

from __future__ import annotations

import copy
from pathlib import Path
import re
from typing import Any, Dict, Mapping, Optional
from urllib.parse import urlencode

from symphony_svts.schema import DomainSpec, read_yaml

DEFAULT_HOW_PROFILES_PATH = Path(__file__).resolve().parents[3] / "standards" / "profiles" / "how.yaml"


def load_how_profiles(path: Optional[Path] = None) -> Dict[str, Dict[str, Any]]:
    raw = read_yaml(path or DEFAULT_HOW_PROFILES_PATH)
    return dict(raw.get("profiles") or {})


def _set_json_path(obj: Dict[str, Any], dotted: str, value: Any) -> None:
    parts = [p for p in dotted.split(".") if p]
    cur = obj
    for key in parts[:-1]:
        nxt = cur.get(key)
        if not isinstance(nxt, dict):
            nxt = {}
            cur[key] = nxt
        cur = nxt
    if parts:
        cur[parts[-1]] = value


def _get_nested(obj: Any, dotted: str) -> Any:
    cur = obj
    for key in dotted.split("."):
        if isinstance(cur, dict) and key in cur:
            cur = cur[key]
        else:
            return None
    return cur


def _fmt_endpoint(ep: str) -> str:
    if not re.search(r"\{([a-zA-Z_]\w*)\}", ep):
        return repr(ep)
    escaped = ep.replace("\\", "\\\\").replace('"', '\\"').replace("{", "{{").replace("}", "}}")
    body = re.sub(r"\{\{([a-zA-Z_]\w*)\}\}", lambda m: "{captured['" + m.group(1) + "']}", escaped)
    return f'f"{body}"'


def expand_parameterized_inputs(node: Dict[str, Any], inputs: Mapping[str, Any]) -> Dict[str, Any]:
    """Applies {pathParam}, ?query, and $.json.path overrides without mutating the source node."""
    out = copy.deepcopy(node)
    endpoint = str(out.get("endpoint") or "")
    query: Dict[str, Any] = {}
    data = copy.deepcopy(out.get("data")) if isinstance(out.get("data"), dict) else {}
    has_json = False
    for key, val in inputs.items():
        if key.startswith("{") and key.endswith("}"):
            endpoint = endpoint.replace(key, str(val))
        elif key.startswith("?"):
            query[key[1:]] = val
        elif key.startswith("$."):
            _set_json_path(data, key[2:], val)
            has_json = True
        else:
            data[key] = val
            has_json = True
    if query:
        sep = "&" if "?" in endpoint else "?"
        endpoint = f"{endpoint}{sep}{urlencode(query)}"
    if out.get("endpoint") is not None:
        out["endpoint"] = endpoint
    if has_json:
        out["data"] = data
    return out


def expand_how_profiles(spec: DomainSpec, profiles: Optional[Dict[str, Dict[str, Any]]] = None) -> DomainSpec:
    """Expands node.profile templates from standards/profiles/how.yaml; explicit node fields always win."""
    catalog = profiles if profiles is not None else load_how_profiles()
    new_nodes = []
    for raw in spec.nodes:
        pname = raw.get("profile")
        if not pname or raw.get("type") in ("ServiceModule", "FrontendLayerGraph", "ArchModule", "TechStackGuard", "DesignPatternCheck", "StructuralBudget"):
            new_nodes.append(raw)
            continue
        if pname not in catalog:
            raise ValueError(f"Node {raw.get('id')!r} references unknown How profile {pname!r}")
        tpl = copy.deepcopy(catalog[pname])
        merged = {**tpl, **raw}
        for section in ("nfr", "readback"):
            if isinstance(tpl.get(section), dict) or isinstance(raw.get(section), dict):
                merged[section] = {**(tpl.get(section) or {}), **(raw.get(section) or {})}
        new_nodes.append(merged)
    return spec.model_copy(update={"nodes": new_nodes})


def render_readback_lines(node: Dict[str, Any], req: str, data_val: Any, exp_status: Optional[int]) -> tuple[list[str], list[str]]:
    """Returns (pre_lines, post_lines) for 2xx ${sent.*} GET round-trips and 4xx before==after rollback."""
    rb = node.get("readback") or {}
    ep = rb.get("endpoint")
    if not ep:
        return [], []
    ep_expr = _fmt_endpoint(ep)
    is_4xx = exp_status is not None and int(exp_status) >= 400
    if (is_4xx and rb.get("rollback_on_4xx")) or rb.get("assert_unchanged"):
        rb_ep = re.sub(r"/\{[a-zA-Z_]\w*\}/?$", "", ep) if (is_4xx and re.search(r"\{[a-zA-Z_]\w*\}", ep)) else ep
        rb_expr = _fmt_endpoint(rb_ep or ep)
        msg = "State mutated on 4xx response" if is_4xx else "State mutated unexpectedly"
        return [f"_svts_before = {req}.get({rb_expr}).json()"], [
            f"_svts_after = {req}.get({rb_expr}).json()",
            f"assert _svts_after == _svts_before, {msg!r}",
        ]
    post: list[str] = []
    if not is_4xx and rb.get("expect_status") is not None:
        post.append(f"assert {req}.get({ep_expr}).status == {int(rb['expect_status'])}")
    if not is_4xx and isinstance(rb.get("assert"), dict):
        post.append(f"_svts_rb = {req}.get({ep_expr}).json()")
        for field, expr in rb["assert"].items():
            if isinstance(expr, str) and expr.startswith("${sent.") and expr.endswith("}") and isinstance(data_val, dict):
                expected = repr(_get_nested(data_val, expr[7:-1]))
            else:
                expected = repr(expr)
            post.append(f"assert _svts_rb.get({field!r}) == {expected}")
    return [], post
