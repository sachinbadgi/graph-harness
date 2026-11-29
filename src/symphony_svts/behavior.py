"""Behavior Binding Registry: Bridges semantic 'Why & What' to operational 'How'."""

import json
from typing import Any, Callable, Dict, List, Optional

BehaviorHandler = Callable[[Dict[str, Any], Dict[str, Any]], str]
RELATION_HANDLERS: Dict[str, BehaviorHandler] = {}
NODE_HANDLERS: Dict[str, BehaviorHandler] = {}


def register_relation_handler(relation: str):
    def decorator(fn: BehaviorHandler):
        RELATION_HANDLERS[relation] = fn
        return fn
    return decorator


def register_node_handler(node_type: str):
    def decorator(fn: BehaviorHandler):
        NODE_HANDLERS[node_type] = fn
        return fn
    return decorator


def _login_role(role_key: str, role_node: Dict[str, Any], context: Dict[str, Any]) -> List[str]:
    p = f"page_{role_key.lower()}" if context.get("multi_role") else "page"
    context["actor"], context["current_role"] = p, role_key
    pages = context.setdefault("pages", set())
    if p in pages:
        return [f"{p}.reload()"]
    pages.add(p)
    context.setdefault("routes", {})[p] = role_node.get("post_login_route")
    lines = [f"{p} = new_context().new_page()"] if p != "page" else []
    return lines + [
        f'{p}.goto({json.dumps(role_node["login_url"])})',
        f'{p}.get_by_role("button", name={json.dumps(role_node["login_button"])}).click()',
    ]


def _ensure_actor(actor: Optional[str], context: Dict[str, Any]) -> List[str]:
    role_node = context.get("roles", {}).get(actor) if actor else None
    if not role_node or actor == context.get("current_role") or not (role_node.get("login_url") and role_node.get("login_button")):
        return []
    return _login_role(actor, role_node, context)


@register_node_handler("ViewState")
def default_viewstate_handler(node: Dict[str, Any], context: Dict[str, Any]) -> str:
    lines = _ensure_actor(node.get("actor") or context.pop("edge_actor", None), context)
    p = context.get("actor", "page")
    routes = context.setdefault("routes", {})
    route = node.get("route")
    if route and route != routes.get(p):
        lines.append(f"{p}.goto({json.dumps(route)})")
        routes[p] = route
    for label, val in node.get("fill", {}).items():
        lines.append(f"{p}.get_by_label({json.dumps(label)}).fill({json.dumps(str(val))})")
    if "form" in node:
        form = node["form"]
        for field in form.get("fields", []):
            lines.append(f'{p}.get_by_label({json.dumps(field["label"])}).fill({json.dumps(str(field["value"]))})')
        if form.get("submit_button"):
            lines.append(f'{p}.get_by_role("button", name={json.dumps(form["submit_button"])}).click()')
    clicks = node.get("click", [])
    scope = f'{p}.get_by_role("listitem").filter(has_text={json.dumps(node["within"])})' if node.get("within") else p
    for btn in ([clicks] if isinstance(clicks, str) else clicks):
        lines.append(f'{scope}.get_by_role("button", name={json.dumps(btn)}).click()')
    if node.get("expect_text"):
        lines.append(f'expect({p}.locator("body")).to_contain_text({json.dumps(node["expect_text"])})')
    if node.get("expect_alert"):
        lines.append(f'expect({p}.get_by_role("alert")).to_contain_text({json.dumps(node["expect_alert"])})')
    if node.get("aria_snapshot"):
        snap = node["aria_snapshot"].strip()
        lines.append(f'expect({p}.locator("body")).to_match_aria_snapshot("""\n{snap}\n""")')
    elif node.get("expect_url"):
        lines.append(f'expect({p}).to_have_url({json.dumps(node["expect_url"])})')
    return "\n".join(lines)


@register_node_handler("Role")
def default_role_handler(node: Dict[str, Any], context: Dict[str, Any]) -> str:
    if not (node.get("login_url") and node.get("login_button")):
        return ""
    role_key = node.get("role") or node["id"]
    return "\n".join(_login_role(role_key, node, context))


@register_node_handler("Endpoint")
def default_endpoint_handler(node: Dict[str, Any], context: Dict[str, Any]) -> str:
    lines = _ensure_actor(node.get("actor") or context.pop("edge_actor", None), context)
    p = context.get("actor", "page")
    method = node.get("method", "get").lower()
    kwargs = "".join(f', {k}={repr(node[k])}' for k in ("data", "headers") if k in node)
    exp_status = node.get("expect_status")
    if node.get("_expect_not_ok"):
        status_line = "assert not response.ok"
    elif exp_status:
        status_line = f"assert response.status == {exp_status}"
    else:
        status_line = "expect(response).to_be_ok()"
    lines += [f'response = {p}.request.{method}({json.dumps(node.get("endpoint", ""))}{kwargs})', status_line]
    if "assert_payload" in node:
        lines.append('payload = response.json()')
        lines.extend(f'assert payload.get({json.dumps(k)}) == {json.dumps(v) if isinstance(v, str) else repr(v)}' for k, v in node["assert_payload"].items())
    return "\n".join(lines)


@register_node_handler("ExternalService")
def default_external_service_handler(node: Dict[str, Any], context: Dict[str, Any]) -> str:
    p = context.get("actor", "page")
    url = node.get("intercept_url") or node.get("url") or "**/api/*"
    status = node.get("status", 200 if node.get("mode", "online") == "online" else 503)
    resp = node.get("response") or node.get("body") or ({"status": "ok"} if status < 400 else {"error": "unavailable"})
    body_str = json.dumps(resp) if isinstance(resp, (dict, list)) else str(resp)
    return f'{p}.route({json.dumps(url)}, lambda r: r.fulfill(status={status}, body={repr(body_str)}))'


def default_invariant_handler(edge: Dict[str, Any], context: Dict[str, Any]) -> str:
    p = context.get("actor", "page")
    inv = edge.get("invariant") or {}
    lines = [f'expect({p}).to_have_url({json.dumps(inv["expect_url"])})'] if inv.get("expect_url") else []
    if inv.get("expect_text"):
        lines.append(f'expect({p}.locator("body")).to_contain_text({json.dumps(inv["expect_text"])})')
    if inv.get("expect_alert"):
        lines.append(f'expect({p}.get_by_role("alert")).to_contain_text({json.dumps(inv["expect_alert"])})')
    if edge.get("observable_delta"):
        d = edge["observable_delta"]
        role = d.get("role", "status")
        text = d.get("contains", "")
        lines.append(f'expect({p}.get_by_role({json.dumps(role)}).filter(has_text={json.dumps(text)})).to_be_visible()')
    return "\n".join(lines)


@register_relation_handler("BLOCKED_BY")
def blocked_by_alias(edge: Dict[str, Any], context: Dict[str, Any]) -> str:
    return default_invariant_handler(edge, context)


def get_node_behavior(node: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> str:
    ctx = context if context is not None else {}
    handler = NODE_HANDLERS.get(node.get("type", "ViewState"), default_viewstate_handler)
    result = handler({**node.get("properties", {}), **node}, ctx)
    ctx.pop("edge_actor", None)
    return result


def get_relation_behavior(edge: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> str:
    rel = edge.get("relation", "TRANSITIONS_TO")
    has_inv = bool(edge.get("invariant") or edge.get("observable_delta"))
    handler = RELATION_HANDLERS.get(rel, default_invariant_handler if has_inv else lambda e, c: "")
    return handler(edge, context or {})
