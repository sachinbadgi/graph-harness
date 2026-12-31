"""Behavior Binding Registry: Bridges semantic 'Why & What' to operational 'How'."""

from dataclasses import dataclass, field
import json
import re
from typing import Any, Callable, Dict, List, Optional, Union

BehaviorHandler = Callable[[Dict[str, Any], Any], str]
RELATION_HANDLERS: Dict[str, BehaviorHandler] = {}
NODE_HANDLERS: Dict[str, BehaviorHandler] = {}


@dataclass
class RenderContext:
    """Typed per-skeleton rendering state passed across behavior handlers."""
    skeleton: Any = None
    actor: str = "page"
    current_role: Optional[str] = None
    edge_actor: Optional[str] = None
    routes: Dict[str, Optional[str]] = field(default_factory=dict)
    pages: set = field(default_factory=set)
    multi_role: bool = False
    roles: Dict[str, Any] = field(default_factory=dict)
    request_client: Optional[str] = None
    case_vars: Dict[str, Any] = field(default_factory=dict)
    parametrize: bool = False

    def pop_edge_actor(self) -> Optional[str]: val, self.edge_actor = self.edge_actor, None; return val

    def get(self, k: str, default: Any = None) -> Any: return getattr(self, k, default)
    def __getitem__(self, k: str) -> Any: return getattr(self, k)
    def __setitem__(self, k: str, v: Any) -> None: setattr(self, k, v)
    def setdefault(self, k: str, default: Any = None) -> Any: return getattr(self, k) if getattr(self, k, None) is not None else (setattr(self, k, default) or getattr(self, k))
    def pop(self, k: str, default: Any = None) -> Any: return self.pop_edge_actor() if k == "edge_actor" else getattr(self, k, default)


def _reg(store: Dict[str, BehaviorHandler], key: str):
    def decorator(fn: BehaviorHandler):
        store[key] = fn
        return fn
    return decorator


class BehaviorRegistry:
    """Instantiable registry of node and relation code-emission handlers."""
    def __init__(self, node_handlers=None, relation_handlers=None): self.node_handlers, self.relation_handlers = dict(node_handlers or {}), dict(relation_handlers or {})

    @classmethod
    def default(cls) -> "BehaviorRegistry": return cls(NODE_HANDLERS, RELATION_HANDLERS)
    def fork(self) -> "BehaviorRegistry": return BehaviorRegistry(self.node_handlers, self.relation_handlers)
    def register_node(self, node_type: str): return _reg(self.node_handlers, node_type)
    def register_relation(self, relation: str): return _reg(self.relation_handlers, relation)


def register_relation_handler(relation: str): return _reg(RELATION_HANDLERS, relation)
def register_node_handler(node_type: str): return _reg(NODE_HANDLERS, node_type)


def snapshot_handlers(): return dict(NODE_HANDLERS), dict(RELATION_HANDLERS)


def restore_handlers(snap): NODE_HANDLERS.clear(); NODE_HANDLERS.update(snap[0]); RELATION_HANDLERS.clear(); RELATION_HANDLERS.update(snap[1])


def _login_role(role_key: str, role_node: Dict[str, Any], context: Dict[str, Any]) -> List[str]:
    p = f"page_{role_key.lower()}" if context.get("multi_role") else "page"
    context["actor"], context["current_role"] = p, role_key
    pages = context.setdefault("pages", set())
    if p in pages:
        return [f"{p}.reload()"]
    pages.add(p)
    context.setdefault("routes", {})[p] = role_node.get("post_login_route")
    lines = [f"{p} = new_context().new_page()"] if p != "page" else []
    if role_node.get("storage_state"):
        return [f'{p} = new_context(storage_state={json.dumps(role_node["storage_state"])}).new_page()']
    return lines + [
        f'{p}.goto({json.dumps(role_node["login_url"])})',
        f'{p}.get_by_role("button", name={json.dumps(role_node["login_button"])}).click()',
    ]


def _ensure_actor(actor: Optional[str], context: Dict[str, Any]) -> List[str]:
    role_node = context.get("roles", {}).get(actor) if actor else None
    skel = context.get("skeleton")
    pin_pi = skel is not None and getattr(getattr(skel, "topology", None), "value", None) == "pi" and context.get("current_role")
    if not role_node or actor == context.get("current_role") or context.get("current_role") == "ANONYMOUS" or pin_pi or not (role_node.get("storage_state") or (role_node.get("login_url") and role_node.get("login_button"))):
        return []
    return _login_role(actor, role_node, context)


def _case_inputs(node: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    inp = (context.get("case_vars") or {}).get("inputs") or {}
    nid = node.get("id")
    if isinstance(inp.get(nid), dict):
        return inp[nid]
    step_ids = {n.get("id") for n in getattr(context.get("skeleton"), "step_nodes", [])}
    if any(k in step_ids and isinstance(v, dict) for k, v in inp.items()):
        return {k: v for k, v in inp.items() if not isinstance(v, dict)}
    return dict(inp)


@register_node_handler("ViewState")
def default_viewstate_handler(node: Dict[str, Any], context: Dict[str, Any]) -> str:
    lines = _ensure_actor(node.get("actor") or context.pop("edge_actor", None), context)
    p = context.get("actor", "page")
    routes = context.setdefault("routes", {})
    route = node.get("route")
    if route and route != routes.get(p):
        lines.append(f"{p}.goto({json.dumps(route)})")
        routes[p] = route
    node_inp = _case_inputs(node, context)
    fills = {**node.get("fill", {}), **{k: v for k, v in node_inp.items() if k in node.get("fill", {}) or "form" not in node}}
    for label, val in fills.items():
        lines.append(f"{p}.get_by_label({json.dumps(label)}).fill({_fmt_captured(str(val))})")
    for label, val in node.get("select", {}).items():
        lines.append(f"{p}.get_by_label({json.dumps(label)}).select_option({_fmt_captured(str(val))})")
    if "form" in node:
        form = node["form"]
        for field in form.get("fields", []):
            act = "select_option" if field.get("type") == "select" else "fill"
            lines.append(f'{p}.get_by_label({json.dumps(field["label"])}).{act}({_fmt_captured(str(node_inp.get(field.get("name", ""), node_inp.get(field["label"], field["value"]))))})')
        if form.get("submit_button"):
            lines.append(f'{p}.get_by_role("button", name={json.dumps(form["submit_button"])}).click()')
    within_role = node.get("within_role", "listitem")
    scope = f'{p}.get_by_role({json.dumps(within_role)}).filter(has_text={_fmt_captured(node["within"])})' if node.get("within") else p
    if node.get("wait_for"):
        lines.append(f'{p}.locator({json.dumps(node["wait_for"])}).wait_for()')
    for role_name, targets in (("tab", node.get("click_tab", [])), ("button", node.get("click", [])), ("link", node.get("click_link", []))):
        for item in ([targets] if isinstance(targets, str) else targets):
            lines.append(f'{scope}.get_by_role({json.dumps(role_name)}, name={json.dumps(item)}).click()')
    if node.get("press"):
        lines.append(f'{p}.keyboard.press({json.dumps(node["press"])})')
    if node.get("expect_text"):
        lines.append(f'expect({p}.locator("body")).to_contain_text({json.dumps(node["expect_text"])})')
    if node.get("expect_alert"):
        lines.append(f'expect({p}.get_by_role("alert")).to_contain_text({json.dumps(node["expect_alert"])})')
    if node.get("aria_snapshot"):
        lines.append(f'expect({p}.locator("body")).to_match_aria_snapshot({json.dumps(node["aria_snapshot"].strip())})')
    elif node.get("expect_url"):
        lines.append(f'expect({p}).to_have_url({json.dumps(node["expect_url"])})')
    for var, sel in node.get("capture_text", {}).items():
        loc = f'{p}.locator({json.dumps(sel["selector"])}).first' if isinstance(sel, dict) and sel.get("first") else f'{p}.locator({json.dumps(sel["selector"] if isinstance(sel, dict) else sel)})'
        lines.append(f'captured[{json.dumps(var)}] = {loc}.inner_text()')
    return "\n".join(lines)


NODE_HANDLERS["ScreenState"] = NODE_HANDLERS["ModalState"] = default_viewstate_handler


@register_node_handler("Role")
def default_role_handler(node: Dict[str, Any], context: Dict[str, Any]) -> str:
    if not (node.get("storage_state") or (node.get("login_url") and node.get("login_button"))):
        context["current_role"] = str(node.get("role") or node["id"]).upper()
        return ""
    role_key = node.get("role") or node["id"]
    return "\n".join(_login_role(role_key, node, context))


NODE_HANDLERS["AuthSessionState"] = default_role_handler


def _fmt_captured(text: str) -> str:
    if not re.search(r"\{([a-zA-Z_]\w*)\}", text):
        return json.dumps(text)
    escaped = text.replace("\\", "\\\\").replace('"', '\\"').replace("{", "{{").replace("}", "}}")
    body = re.sub(r"\{\{([a-zA-Z_]\w*)\}\}", lambda m: "{captured['" + m.group(1) + "']}", escaped)
    return f'f"{body}"'


def _fmt_expr(val: Any) -> str:
    if isinstance(val, str):
        return _fmt_captured(val) if re.search(r"\{([a-zA-Z_]\w*)\}", val) else repr(val)
    if isinstance(val, dict):
        return "{" + ", ".join(f"{repr(k)}: {_fmt_expr(v)}" for k, v in val.items()) + "}"
    return repr(val)


def _json_get(path: str) -> str:
    return f"payload.get({json.dumps(path)})" if "." not in path else f'__import__("functools").reduce(lambda d, k: d.get(k) if isinstance(d, dict) else (d[int(k)] if isinstance(d, list) and k.isdigit() and int(k) < len(d) else None), {json.dumps(path.split("."))}, payload)'


def _assert_payload_line(k: str, v: Any) -> str:
    expr = _json_get(k)
    checks = {"$exists": f"assert {expr} is not None", "$number": f"assert isinstance({expr}, (int, float))", "$string": f"assert isinstance({expr}, str)"}
    return checks[v] if isinstance(v, str) and v in checks else f"assert {expr} == {json.dumps(v) if isinstance(v, str) else repr(v)}"


@register_node_handler("Endpoint")
def default_endpoint_handler(node: Dict[str, Any], context: Any) -> str:
    if node.get("deferred"):
        return default_external_service_handler({**node, "intercept_url": node.get("intercept_url") or node.get("endpoint") or "**/api/*"}, context)
    lines = _ensure_actor(node.get("actor") or context.pop("edge_actor", None), context)
    p = context.get("actor", "page")
    req = f"{p}.request" if p != "page" else (context.get("request_client") or "page.request")
    method = node.get("method", "get").lower()
    cv = context.get("case_vars") or {}
    data_val = dict(node["data"]) if isinstance(node.get("data"), dict) else ({} if (cv.get("inputs") and method in ("post", "put", "patch")) else node.get("data"))
    ep, node_inp = node.get("endpoint", ""), _case_inputs(node, context)
    if any(k.startswith(("{", "?", "$.")) for k in node_inp):
        from symphony_svts.profiles.how_profiles import expand_parameterized_inputs
        _r = expand_parameterized_inputs({**node, "data": data_val}, node_inp); ep, data_val, node_inp = _r.get("endpoint", ep), _r.get("data", data_val), {}
    if isinstance(data_val, dict):
        if node_inp:
            data_val.update(node_inp)
        if "boundary_value" in cv:
            data_val[node.get("boundary_field", "value")] = cv["boundary_value"]
        if isinstance(cv.get("mcdc"), dict):
            data_val.update({k: v for k, v in cv["mcdc"].items() if k != "_expected_pass"})
    hdrs = dict(node.get("headers") or {})
    if cv.get("as_of"): hdrs.setdefault("X-As-Of-Date", "__SVTS_AS_OF__" if context.get("parametrize") else str(cv["as_of"]))
    hdrs_expr = repr(hdrs).replace("'__SVTS_AS_OF__'", "case_meta['as_of']") if (cv.get("as_of") and context.get("parametrize")) else repr(hdrs)
    hdr_str = " ".join(str(v).lower() for k, v in hdrs.items() if k.lower() == "content-type")
    is_json, is_form = "json" in hdr_str, "form-urlencoded" in hdr_str
    data_arg = repr(json.dumps(data_val)) if (is_json and isinstance(data_val, (dict, list))) else _fmt_expr(data_val)
    arg_name = "form" if (is_form and isinstance(data_val, dict)) else "data"
    kwargs = (f', {arg_name}={data_arg}' if data_val is not None else "") + (f', headers={hdrs_expr}' if hdrs and not is_form else "")
    exp_status = node.get("expect_status")
    if node.get("_expect_not_ok"):
        status_line = "assert not response.ok"
    elif exp_status:
        status_line = f"assert response.status == {exp_status}"
    else:
        status_line = "expect(response).to_be_ok()"
    ep_expr, pre_rb, post_rb = _fmt_captured(ep), [], []
    if node.get("readback"):
        from symphony_svts.profiles.how_profiles import render_readback_lines; pre_rb, post_rb = render_readback_lines(node, req, data_val, exp_status)
    lines += [*pre_rb, f'response = {req}.{method}({ep_expr}{kwargs})', status_line]
    if "assert_payload" in node or "capture" in node:
        lines.append('payload = response.json()')
    if "assert_payload" in node:
        lines.extend(_assert_payload_line(k, v) for k, v in node["assert_payload"].items())
    for var, key in node.get("capture", {}).items():
        lines.append(f'captured[{json.dumps(var)}] = {_json_get(key)}')
    return "\n".join(lines + post_rb)


NODE_HANDLERS["ApiEndpointState"] = default_endpoint_handler


@register_node_handler("BatchJobState")
def default_batch_handler(node: Dict[str, Any], context: Dict[str, Any]) -> str:
    ex, cv = node.get("execution") or {}, context.get("case_vars") or {}
    if node.get("endpoint") or ex:
        p = context.get("actor", "page")
        req = f"{p}.request" if p != "page" else (context.get("request_client") or "page.request")
        method, ep, as_of = node.get("method", "post").lower(), node.get("endpoint", ""), cv.get("as_of")
        hdr_kw = ", headers={'X-As-Of-Date': case_meta['as_of']}" if (as_of and context.get("parametrize")) else (f", headers={repr({'X-As-Of-Date': str(as_of)})}" if as_of else "")
        lines = [f"_svts_batch_before = {req}.get({ex['before_snapshot']!r}).json()"] if ex.get("before_snapshot") else []
        lines += [f"response = {req}.{method}({ep!r}{hdr_kw})", f"assert response.status == {node['expect_status']}" if node.get("expect_status") else "expect(response).to_be_ok()"]
        if isinstance(ex.get("poll"), dict):
            lines.append(default_async_queue_handler({"poll_endpoint": ex["poll"].get("endpoint", node.get("endpoint", "")), "expect_status_text": ex["poll"].get("expect_text", "completed"), "timeout_ms": ex["poll"].get("timeout_ms", 5000)}, context))
        if ex.get("after_snapshot"): lines.append(f"_svts_batch_after = {req}.get({ex['after_snapshot']!r}).json()")
        if node.get("local_stub"): lines += [f"svts_local_stub.assert_outbound({o.get('method', 'post')!r}, {o['path']!r}, min_calls={int(o.get('min_calls', 1))})" for o in ex.get("assert_outbound") or []]
        return "\n".join(lines)
    cmd = node.get("command")
    assert isinstance(cmd, list) and cmd and all(isinstance(x, str) for x in cmd), "BatchJobState command must be non-empty list[str]"
    if cv.get("as_of") or cv.get("inputs"):
        extra = {**({"SVTS_AS_OF": str(cv["as_of"])} if cv.get("as_of") else {}), **({"SVTS_INPUTS": json.dumps(cv["inputs"])} if cv.get("inputs") else {})}
        return f"import os, subprocess\nsubprocess.run({repr(cmd)}, check=True, env={{**os.environ, **{repr(extra)}}})"
    return f"import subprocess\nsubprocess.run({repr(cmd)}, check=True)"


@register_node_handler("AsyncQueueState")
def default_async_queue_handler(node: Dict[str, Any], context: Dict[str, Any]) -> str:
    p = context.get("actor", "page")
    req = f"{p}.request" if p != "page" else (context.get("request_client") or "page.request")
    url = _fmt_captured(node.get("poll_endpoint", "/api/state"))
    exp = json.dumps(node.get("expect_status_text", "completed"))
    iters = max(1, int(node.get("timeout_ms", 5000)) // 100)
    as_of = (context.get("case_vars") or {}).get("as_of")
    hdr_kw = (", headers={'X-As-Of-Date': case_meta['as_of']}" if (as_of and context.get("parametrize")) else (f", headers={repr({'X-As-Of-Date': str(as_of)})}" if as_of else ""))
    return f"for _ in range({iters}):\n    if {exp} in {req}.get({url}{hdr_kw}).text(): break\n    threading.Event().wait(0.1)\nassert {exp} in {req}.get({url}{hdr_kw}).text()"


@register_node_handler("ExternalService")
def default_external_service_handler(node: Dict[str, Any], context: Dict[str, Any]) -> str:
    p = context.get("actor", "page")
    url = node.get("intercept_url") or node.get("url") or "**/api/*"
    status = node.get("status", 200 if node.get("mode", "online") == "online" else 503)
    resp = node.get("response") or node.get("body") or ({"status": "ok"} if status < 400 else {"error": "unavailable"})
    body_str = json.dumps(resp) if isinstance(resp, (dict, list)) else str(resp)
    if node.get("local_stub"):
        return f'svts_local_stub.set_route({json.dumps(node.get("method", "get"))}, {json.dumps(url)}, {status}, {repr(body_str)})'
    return f'{p}.route({json.dumps(url)}, lambda r: r.fulfill(status={status}, body={repr(body_str)}))'


def default_invariant_handler(edge: Dict[str, Any], context: Dict[str, Any]) -> str:
    p = context.get("actor", "page")
    inv = edge.get("invariant") or {}
    lines: List[str] = []
    skel_nodes = getattr(context.get("skeleton"), "step_nodes", None) or []
    last_is_api = bool(skel_nodes and skel_nodes[-1].get("type") in ("ApiEndpointState", "Endpoint"))
    if inv.get("expect_text") and (last_is_api or context.get("request_client")):
        lines.append(f'assert {json.dumps(inv["expect_text"])} in response.text()')
    if not context.get("request_client"):
        if inv.get("expect_url"):
            lines.append(f'expect({p}).to_have_url({json.dumps(inv["expect_url"])})')
        if inv.get("expect_text") and not last_is_api:
            lines.append(f'expect({p}.locator("body")).to_contain_text({json.dumps(inv["expect_text"])})')
        if inv.get("expect_alert"):
            lines.append(f'expect({p}.get_by_role("alert")).to_contain_text({json.dumps(inv["expect_alert"])})')
        lines.extend(f'expect({p}.get_by_role({json.dumps(s["role"])}, name={json.dumps(s["name"])})).to_be_visible()' if isinstance(s, dict) and s.get("name") else f'expect({p}.get_by_role({json.dumps(s["role"] if isinstance(s, dict) else str(s))}).first).to_be_visible()' for s in inv.get("expect_roles", []))
        if edge.get("observable_delta"):
            d = edge["observable_delta"]
            role, text = d.get("role", "status"), d.get("contains", "")
            lines.append(f'expect({p}.get_by_role({json.dumps(role)}).filter(has_text={json.dumps(text)})).to_be_visible()')
    if inv.get("expect_status"):
        lines.append(f'assert response.status == {int(inv["expect_status"])}')
    if inv.get("assert_payload"):
        lines.append("payload = response.json()")
        lines.extend(_assert_payload_line(k, v) for k, v in inv["assert_payload"].items())
    return "\n".join(lines)


RELATION_HANDLERS["BLOCKED_BY"] = default_invariant_handler


def get_node_behavior(node: Dict[str, Any], context: Optional[Union[RenderContext, Dict[str, Any]]] = None, registry: Optional[BehaviorRegistry] = None) -> str:
    ctx = context if context is not None else RenderContext()
    handlers = registry.node_handlers if registry else NODE_HANDLERS
    result = handlers.get(node.get("type", "ViewState"), default_viewstate_handler)({**node.get("properties", {}), **node}, ctx)
    ctx.pop("edge_actor", None)
    return result


def get_relation_behavior(edge: Dict[str, Any], context: Optional[Union[RenderContext, Dict[str, Any]]] = None, registry: Optional[BehaviorRegistry] = None) -> str:
    rel = edge.get("relation", "TRANSITIONS_TO")
    has_inv = bool(edge.get("invariant") or edge.get("observable_delta"))
    handlers = registry.relation_handlers if registry else RELATION_HANDLERS
    return handlers.get(rel, default_invariant_handler if has_inv else lambda e, c: "")(edge, context if context is not None else RenderContext())
