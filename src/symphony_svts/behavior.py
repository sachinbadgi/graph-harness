"""Behavior Binding Registry: Bridges semantic 'Why & What' to operational 'How'."""

import json
from typing import Any, Callable, Dict, Optional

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


@register_node_handler("ViewState")
def default_viewstate_handler(node: Dict[str, Any], context: Dict[str, Any]) -> str:
    lines = []
    if node.get("route"):
        lines.append(f'page.goto("{node["route"]}")')
    if "form" in node:
        form = node["form"]
        for field in form.get("fields", []):
            lines.append(f'page.get_by_label("{field["label"]}").fill("{field["value"]}")')
        if form.get("submit_button"):
            lines.append(f'page.get_by_role("button", name="{form["submit_button"]}").click()')
    if node.get("aria_snapshot"):
        snap = node["aria_snapshot"].strip()
        lines.append(f'expect(page.locator("body")).to_match_aria_snapshot("""\n{snap}\n""")')
    elif node.get("expect_url"):
        lines.append(f'expect(page).to_have_url("{node["expect_url"]}")')
    return "\n".join(lines)


@register_node_handler("Endpoint")
def default_endpoint_handler(node: Dict[str, Any], context: Dict[str, Any]) -> str:
    method = node.get("method", "get").lower()
    lines = [f'response = page.request.{method}("{node.get("endpoint", "")}")', 'expect(response).to_be_ok()']
    if "assert_payload" in node:
        lines.append('payload = response.json()')
        for k, v in node["assert_payload"].items():
            val_repr = f'"{v}"' if isinstance(v, str) else v
            lines.append(f'assert payload.get("{k}") == {val_repr}')
    return "\n".join(lines)


@register_node_handler("ExternalService")
def default_external_service_handler(node: Dict[str, Any], context: Dict[str, Any]) -> str:
    url = node.get("intercept_url") or node.get("url") or "**/api/*"
    status = node.get("status", 200 if node.get("mode", "online") == "online" else 503)
    resp = node.get("response") or node.get("body") or ({"status": "ok"} if status < 400 else {"error": "unavailable"})
    body_str = json.dumps(resp) if isinstance(resp, (dict, list)) else str(resp)
    return f'page.route("{url}", lambda r: r.fulfill(status={status}, body=\'{body_str}\'))'


def default_invariant_handler(edge: Dict[str, Any], context: Dict[str, Any]) -> str:
    inv = edge.get("invariant", {})
    lines = [f'expect(page).to_have_url("{inv["expect_url"]}")'] if inv.get("expect_url") else []
    if inv.get("expect_text"):
        lines.append(f'expect(page.locator("body")).to_contain_text("{inv["expect_text"]}")')
    if inv.get("expect_alert"):
        lines.append(f'expect(page.get_by_role("alert")).to_contain_text("{inv["expect_alert"]}")')
    if edge.get("observable_delta"):
        d = edge["observable_delta"]
        role = d.get("role", "status")
        text = d.get("contains", "")
        lines.append(f'expect(page.get_by_role("{role}").filter(has_text="{text}")).to_be_visible()')
    return "\n".join(lines)


@register_relation_handler("BLOCKED_BY")
def blocked_by_alias(edge: Dict[str, Any], context: Dict[str, Any]) -> str:
    return default_invariant_handler(edge, context)


def get_node_behavior(node: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> str:
    return NODE_HANDLERS.get(node.get("type", "ViewState"), default_viewstate_handler)(node, context or {})


def get_relation_behavior(edge: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> str:
    rel = edge.get("relation", "TRANSITIONS_TO")
    has_inv = "invariant" in edge or "observable_delta" in edge
    handler = RELATION_HANDLERS.get(rel, default_invariant_handler if has_inv else lambda e, c: "")
    return handler(edge, context or {})
