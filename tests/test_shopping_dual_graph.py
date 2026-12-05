"""Tests for shopping_app and many-to-many What-to-How dual-graph test generation without modifying How."""

import hashlib
import inspect
from pathlib import Path
from playwright.sync_api import Playwright, expect
import yaml

from shopping_app.app import create_shopping_server
from symphony_svts.codegen import compile_spec, expand_skeleton_cases, generate_tests, render_skeleton_test
from symphony_svts.dual_graph import HOW_TYPES, WHAT_TYPES, build_dual_kg, find_unbound_whats
from symphony_svts.schema import DomainSpec, merge_specs


SHOPPING_DIR = Path(__file__).resolve().parent.parent / "examples" / "shopping"


def _compose_to_file(what_filename: str, tmp_path: Path, base_url: str = "http://127.0.0.1:8000") -> Path:
    how_raw = yaml.safe_load((SHOPPING_DIR / "how.yaml").read_text(encoding="utf-8"))
    what_raw = yaml.safe_load((SHOPPING_DIR / what_filename).read_text(encoding="utf-8"))
    how_spec = DomainSpec(**{**how_raw, "base_url": base_url})
    what_spec = DomainSpec(**{**what_raw, "base_url": base_url})
    merged = merge_specs(how_spec, what_spec, domain=f"Merged_{what_spec.domain}", strict=True)
    assert merged.reset_endpoint == "/reset"
    out = tmp_path / f"merged_{what_filename}"
    out.write_text(yaml.safe_dump(merged.model_dump(exclude_none=True)), encoding="utf-8")
    return out


def test_what_base_prunes_redundant_ui_and_merges_many_to_one_invariants(tmp_path: Path):
    spec_path = _compose_to_file("what_base.yaml", tmp_path)
    spec, skeletons, _ = compile_spec(str(spec_path), strict=True)
    g_what, g_how = build_dual_kg(spec)

    assert find_unbound_whats(g_what, spec.bindings) == []
    assert all(g_what.nodes[n]["type"] in WHAT_TYPES for n in g_what.nodes())
    assert all(g_how.nodes[n]["type"] in HOW_TYPES for n in g_how.nodes())

    selected_nodes = {n for s in skeletons for n in s.path}
    # any_how prefers low-cost API path over UI path for Req_AddToCart
    assert "How_ApiCartAdd" in selected_nodes
    assert "How_UiAddToCart" not in selected_nodes
    # Many-to-1: How_ApiCheckout merges Req_PlaceOrder + Rule_FreeShipping invariants
    checkout_skel = next(s for s in skeletons if "How_ApiCheckout" in s.path)
    code = render_skeleton_test(checkout_skel, reset_endpoint=spec.reset_endpoint)
    assert "CONFIRMED" in code
    assert "free_shipping" in code
    # PI RBAC barriers retained
    assert "How_Admin" in selected_nodes
    assert "How_ApiAdminProducts" in selected_nodes


def test_what_thorough_regenerates_ui_and_api_tests_without_changing_how(tmp_path: Path):
    how_bytes_before = hashlib.sha256((SHOPPING_DIR / "how.yaml").read_bytes()).digest()

    base_path = _compose_to_file("what_base.yaml", tmp_path)
    thorough_path = _compose_to_file("what_thorough.yaml", tmp_path)

    base_files = generate_tests(str(base_path), output_dir=str(tmp_path / "gen_base"), strict=True)
    thorough_files = generate_tests(str(thorough_path), output_dir=str(tmp_path / "gen_thorough"), strict=True)

    how_bytes_after = hashlib.sha256((SHOPPING_DIR / "how.yaml").read_bytes()).digest()
    assert how_bytes_before == how_bytes_after

    thorough_joined = "\n".join(Path(f).read_text(encoding="utf-8") for f in thorough_files)
    assert len(thorough_files) > len(base_files)
    assert "Add Mechanical Keyboard to Cart" in thorough_joined
    assert "Place Order" in thorough_joined
    assert "Free Shipping: True" in thorough_joined


def test_what_rules_covers_shipping_gold_promo_empty_and_admin(tmp_path: Path):
    spec_path = _compose_to_file("what_rules.yaml", tmp_path)
    spec, skeletons, _ = compile_spec(str(spec_path), strict=True)
    g_what, _ = build_dual_kg(spec)
    assert find_unbound_whats(g_what, spec.bindings) == []

    selected_nodes = {n for s in skeletons for n in s.path}
    for expected in (
        "How_ApiProducts",
        "How_ApiCartClear",
        "How_ApiCartAdd",
        "How_ApiCheckout",
        "How_ApiCartAddSecond",
        "How_UiCartEmpty",
        "How_UiCheckoutEmptyAlert",
        "How_UiCheckoutGoldView",
        "How_AdminAllowed",
        "How_ApiAdminCreate",
    ):
        assert expected in selected_nodes

    gen_files = generate_tests(str(spec_path), output_dir=str(tmp_path / "gen_rules"), strict=True)
    # Single reusable How_ApiCartAdd->How_ApiCheckout skeleton expands into multiple parameterized rule cases
    assert len([f for f in gen_files if "How_ApiCartAdd_How_ApiCheckout" in f]) >= 3


def test_shopping_full_coverage_mcdc_and_negative_boundaries(tmp_path: Path):
    how_raw = yaml.safe_load((SHOPPING_DIR / "how.yaml").read_text(encoding="utf-8"))
    what_raw = {
        "domain": "ShopSphereWhatFull",
        "nodes": [
            {
                "id": "Rule_FreeShippingMCDC",
                "type": "Rule",
                "conditions": ["is_gold", "subtotal_ge_100"],
                "constraint": {"min": 50.0, "boundary": 50.0, "epsilon": 1.0},
                "oracle": {"expect_status": 400},
            }
        ],
        "edges": [],
        "bindings": [
            {
                "what_id": "Rule_FreeShippingMCDC",
                "how_targets": ["How_Catalog", "How_ApiCheckout"],
                "channel": "api",
                "policy": "all_variants",
            }
        ],
    }
    merged = merge_specs(DomainSpec(**how_raw), DomainSpec(**what_raw), domain="Merged_Full", strict=True)
    spec_path = tmp_path / "merged_full.yaml"
    spec_path.write_text(yaml.safe_dump(merged.model_dump(exclude_none=True)), encoding="utf-8")

    _, skeletons, _ = compile_spec(str(spec_path), strict=True, coverage="full")
    target_skel = next(s for s in skeletons if "How_Catalog" in s.path and "How_ApiCheckout" in s.path)
    cases = expand_skeleton_cases(target_skel, coverage="full")
    assert any("mcdc" in c for c in cases)
    assert any(c.get("boundary_value") == 49.0 and c.get("expect_ok") is False for c in cases)


def test_live_shopping_website_executes_generated_tests(playwright: Playwright, tmp_path: Path):
    server, port = create_shopping_server(port=0)
    base = f"http://127.0.0.1:{port}"
    try:
        for what_file, sub_dir in [
            ("what_base.yaml", "live_base"),
            ("what_thorough.yaml", "live_thorough"),
            ("what_rules.yaml", "live_rules"),
        ]:
            spec_path = _compose_to_file(what_file, tmp_path, base_url=base)
            gen_files = generate_tests(str(spec_path), output_dir=str(tmp_path / sub_dir), strict=True)
            assert gen_files

            browser = playwright.chromium.launch()
            try:
                for gf in gen_files:
                    code = Path(gf).read_text(encoding="utf-8")
                    ns: dict = {}
                    exec(compile(code, gf, "exec"), ns)
                    test_fns = [v for k, v in ns.items() if k.startswith("test_svts_") and callable(v)]
                    assert len(test_fns) == 1
                    fn = test_fns[0]
                    params = list(inspect.signature(fn).parameters.keys())
                    ctx = browser.new_context(base_url=base)
                    try:
                        page = ctx.new_page()
                        if "new_context" in params:
                            fn(lambda **kw: browser.new_context(base_url=base, **kw), page)
                        elif "page" in params:
                            fn(page)
                        elif "playwright" in params:
                            fn(playwright)
                        else:
                            fn()
                    finally:
                        ctx.close()
            finally:
                browser.close()
    finally:
        server.shutdown()


def test_live_shopping_exercises_new_framework_improvements(playwright: Playwright, tmp_path: Path):
    """Live E2E verification of select, press, click_link, wait_for, capture_text.first, dot-path JSON, ExternalService, multi-branch how_targets, merge_specs base_url, api_only teardown, CLI generate, and plugin markers."""
    import subprocess
    import sys
    from symphony_svts.tooling.cli import main as cli_main
    from symphony_svts.tooling.report import compute_dual_coverage

    server, port = create_shopping_server(port=0)
    base = f"http://127.0.0.1:{port}"
    try:
        how_spec = DomainSpec(
            domain="ShopNewHow",
            base_url=base,
            nodes=[
                {
                    "id": "How_Catalog", "type": "ScreenState", "route": "/",
                    "select": {"Currency": "EUR"}, "press": "Tab", "wait_for": "#catalog-status",
                    "capture_text": {"title": {"selector": "h1", "first": True}},
                    "click_link": "Checkout", "expect_url": f"{base}/checkout",
                },
                {
                    "id": "How_ApiCart", "type": "ApiEndpointState", "method": "get", "endpoint": "/api/cart",
                    "assert_payload": {"meta.currency": "USD"}, "capture": {"store": "meta.store"},
                },
                {"id": "How_ApiProducts", "type": "ApiEndpointState", "method": "get", "endpoint": "/api/products"},
                {"id": "How_ExtFx", "type": "ExternalService", "intercept_url": "**/api/fx", "status": 200},
            ],
            edges=[
                {"source": "How_Catalog", "target": "How_ApiCart", "relation": "CALLS_ENDPOINT"},
                {"source": "How_ApiCart", "target": "How_ApiProducts", "relation": "CALLS_ENDPOINT", "teardown_endpoint": "/reset"},
                {"source": "How_Catalog", "target": "How_ExtFx", "relation": "CALLS_ENDPOINT"},
            ],
        )
        what_spec = DomainSpec(
            domain="ShopNewWhat",
            nodes=[
                {"id": "What_Multi", "type": "Requirement"},
                {"id": "What_Fx", "type": "Requirement"},
            ],
            edges=[],
            bindings=[
                {"what_id": "What_Multi", "how_targets": ["How_Catalog", "How_ApiCart", "How_ApiProducts"], "channel": "hybrid", "policy": "all_variants"},
                {"what_id": "What_Fx", "how_targets": ["How_ExtFx"], "channel": "api", "policy": "any_how"},
            ],
        )
        merged = merge_specs(how_spec, what_spec, domain="ShopNewMerged", strict=True)
        assert merged.base_url == base

        spec_path = tmp_path / "shop_new.yaml"
        spec_path.write_text(yaml.safe_dump(merged.model_dump(exclude_none=True)), encoding="utf-8")
        spec, skeletons, _ = compile_spec(str(spec_path), strict=True)
        cov = compute_dual_coverage(spec, skeletons)
        assert cov["binding_satisfaction"] == 1.0

        gen_dir = tmp_path / "gen_new"
        assert cli_main(["generate", str(spec_path), "--out", str(gen_dir)]) == 0
        gen_files = sorted(gen_dir.glob("test_svts_*.py"))
        assert gen_files
        assert any('api.post("/reset")' in gf.read_text(encoding="utf-8") for gf in gen_files)

        # Verify generated tests run via pytest outside repo config without PytestUnknownMarkWarning
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", str(gen_dir), "-q", f"--base-url={base}", "-W", "error::pytest.PytestUnknownMarkWarning"],
            capture_output=True, text=True, check=False,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr

        browser = playwright.chromium.launch()
        try:
            for gf in gen_files:
                ns: dict = {}
                exec(compile(gf.read_text(encoding="utf-8"), str(gf), "exec"), ns)
                fn = next(v for k, v in ns.items() if k.startswith("test_svts_") and callable(v))
                params = list(inspect.signature(fn).parameters.keys())
                ctx = browser.new_context(base_url=base)
                try:
                    if "page" in params:
                        page = ctx.new_page()
                        fn(page)
                        if "How_ExtFx" in gf.name:
                            assert page.evaluate("fetch('/api/fx').then(r => r.json())") == {"status": "ok"}
                    elif "playwright" in params:
                        fn(playwright)
                finally:
                    ctx.close()
        finally:
            browser.close()
    finally:
        server.shutdown()


def test_live_shopping_directory_cli_and_what_dot_path_invariant(tmp_path: Path):
    """Live E2E: CLI generate on a modular spec directory with --coverage/--strict and What-invariant dot-path assert_payload."""
    import subprocess
    import sys
    from symphony_svts.tooling.cli import main as cli_main

    server, port = create_shopping_server(port=0)
    base = f"http://127.0.0.1:{port}"
    try:
        spec_dir = tmp_path / "modular_shop"
        spec_dir.mkdir()
        (spec_dir / "how.yaml").write_text(
            yaml.safe_dump({
                "domain": "DirShopHow",
                "base_url": base,
                "nodes": [
                    {"id": "How_Home", "type": "ScreenState", "route": "/"},
                    {"id": "How_ApiCart", "type": "ApiEndpointState", "method": "get", "endpoint": "/api/cart"},
                ],
                "edges": [{"source": "How_Home", "target": "How_ApiCart", "edge_type": "ApiCallEdge"}],
            }),
            encoding="utf-8",
        )
        (spec_dir / "what.yaml").write_text(
            yaml.safe_dump({
                "nodes": [{"id": "What_CartCurrency", "type": "Requirement"}],
                "edges": [],
                "bindings": [{
                    "what_id": "What_CartCurrency",
                    "how_targets": ["How_ApiCart"],
                    "channel": "api",
                    "policy": "any_how",
                    "invariant": {"assert_payload": {"meta.currency": "USD"}},
                }],
            }),
            encoding="utf-8",
        )
        gen_dir = tmp_path / "gen_dir"
        assert cli_main(["coverage", str(spec_dir), "--coverage", "edge"]) == 0
        assert cli_main(["generate", str(spec_dir), "--out", str(gen_dir), "--coverage", "edge", "--strict"]) == 0
        gen_files = sorted(gen_dir.glob("test_svts_*.py"))
        assert gen_files and '["meta", "currency"]' in gen_files[0].read_text(encoding="utf-8")

        proc = subprocess.run(
            [sys.executable, "-m", "pytest", str(gen_dir), "-q", f"--base-url={base}"],
            capture_output=True, text=True, check=False,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
    finally:
        server.shutdown()


def test_live_shopping_local_stub_async_queue_and_dynamic_schema(playwright: Playwright, tmp_path: Path):
    """Live E2E: in-process svts_local_stub + api_only AsyncQueueState polling + mastery=external dynamic_schema."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import json
    import threading
    from symphony_svts.tooling.cli import main as cli_main

    routes: dict = {}

    class StubHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            st, body = routes.get(("get", self.path), (404, '{"error":"missing"}'))
            self.send_response(st)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body.encode("utf-8"))

        def log_message(self, *args):
            pass

    stub_srv = ThreadingHTTPServer(("127.0.0.1", 0), StubHandler)
    threading.Thread(target=stub_srv.serve_forever, daemon=True).start()

    class LocalStub:
        url = f"http://127.0.0.1:{stub_srv.server_address[1]}"

        def set_route(self, method: str, path: str, status: int, body: str) -> None:
            routes[(method.lower(), path)] = (status, body)

    stub = LocalStub()
    server, port = create_shopping_server(port=0, external_quote_url=stub.url)
    base = f"http://127.0.0.1:{port}"
    try:
        spec_dir = tmp_path / "ext_async_shop"
        spec_dir.mkdir()
        (spec_dir / "how.yaml").write_text(
            yaml.safe_dump({
                "domain": "ExtAsyncHow",
                "base_url": base,
                "nodes": [
                    {"id": "How_ExtQuote", "type": "ExternalService", "local_stub": True, "method": "get", "intercept_url": "/ext/quote", "status": 200, "response": {"price": 99.0}},
                    {"id": "How_CreateExtOrder", "type": "ApiEndpointState", "method": "post", "endpoint": "/api/external/orders", "headers": {"Content-Type": "application/json"}, "data": {}, "expect_status": 201, "assert_payload": {"quote.price": 99.0}, "capture": {"job_id": "job_id"}},
                    {"id": "How_PollOrderJob", "type": "AsyncQueueState", "poll_endpoint": "/api/jobs/{job_id}", "expect_status_text": "completed", "timeout_ms": 5000},
                ],
                "edges": [
                    {"source": "How_ExtQuote", "target": "How_CreateExtOrder", "edge_type": "ApiCallEdge"},
                    {"source": "How_CreateExtOrder", "target": "How_PollOrderJob", "edge_type": "ApiCallEdge"},
                ],
            }),
            encoding="utf-8",
        )
        (spec_dir / "what.yaml").write_text(
            yaml.safe_dump({
                "nodes": [{"id": "What_ExternalOrderFlow", "type": "BusinessEntity", "mastery": "external", "external_service": "How_ExtQuote", "dynamic_schema": {"order_id": "uuid", "customer_email": "email"}}],
                "edges": [],
                "bindings": [{"what_id": "What_ExternalOrderFlow", "how_targets": ["How_ExtQuote", "How_CreateExtOrder", "How_PollOrderJob"], "channel": "api", "policy": "any_how"}],
            }),
            encoding="utf-8",
        )
        gen_dir = tmp_path / "gen_ext_async"
        assert cli_main(["generate", str(spec_dir), "--out", str(gen_dir), "--strict"]) == 0
        gen_files = sorted(gen_dir.glob("test_svts_*.py"))
        assert len(gen_files) == 1
        code = gen_files[0].read_text(encoding="utf-8")
        assert "page." not in code and "svts_local_stub.set_route(" in code and "api.get(" in code

        ns: dict = {}
        exec(compile(code, str(gen_files[0]), "exec"), ns)
        fn = next(v for k, v in ns.items() if k.startswith("test_svts_") and callable(v))
        fn(playwright, stub)
    finally:
        server.shutdown()
        stub_srv.shutdown()


def test_live_shopping_enhanced_workflows_and_svts_features(playwright: Playwright, tmp_path: Path):
    """Live E2E: cart remove (within), order history (/orders + aria_snapshot + capture), admin UI form, external 403 write-protection, and AST rule."""
    from symphony_svts.tooling.cli import main as cli_main

    server, port = create_shopping_server(port=0)
    base = f"http://127.0.0.1:{port}"
    try:
        spec_dir = tmp_path / "enhanced_shop"
        spec_dir.mkdir()
        (spec_dir / "how.yaml").write_text(
            yaml.safe_dump({
                "domain": "EnhancedShopHow",
                "base_url": base,
                "nodes": [
                    {"id": "Role_Admin", "type": "Role", "role": "ADMIN", "login_url": "/login", "login_button": "Sign In as Admin"},
                    {"id": "How_AdminForm", "type": "ScreenState", "route": "/admin", "actor": "ADMIN", "form": {"fields": [{"label": "Product Name", "value": "Laptop Stand"}, {"label": "Price", "value": "55.00"}], "submit_button": "Add Product"}, "expect_text": "Laptop Stand"},
                    {"id": "How_CatalogAdd", "type": "ScreenState", "route": "/", "click": "Add Mechanical Keyboard to Cart", "expect_text": "Mechanical Keyboard"},
                    {"id": "How_CartRemove", "type": "ScreenState", "route": "/cart", "within": "Mechanical Keyboard", "within_role": "listitem", "click": "Remove", "expect_text": "Your cart is empty."},
                    {"id": "How_ApiAdd", "type": "ApiEndpointState", "method": "post", "endpoint": "/api/cart/add", "headers": {"Content-Type": "application/json"}, "data": {"product_id": "kb-01", "qty": 1}, "expect_status": 200},
                    {"id": "How_ApiCheckout", "type": "ApiEndpointState", "method": "post", "endpoint": "/api/checkout", "headers": {"Content-Type": "application/json"}, "data": {}, "expect_status": 200, "capture": {"order_id": "order_id"}},
                    {"id": "How_ApiGetOrder", "type": "ApiEndpointState", "method": "get", "endpoint": "/api/orders/{order_id}", "expect_status": 200, "assert_payload": {"status": "CONFIRMED"}},
                    {"id": "How_OrdersUi", "type": "ScreenState", "route": "/orders", "aria_snapshot": "- banner:\n  - heading \"Order History\" [level=1]\n- main:\n  - list:\n    - listitem: /CONFIRMED/"},
                    {"id": "How_ExtOrderPatch", "type": "ApiEndpointState", "method": "patch", "endpoint": "/api/external/orders/ext-1", "headers": {"Content-Type": "application/json"}, "data": {"status": "HACKED"}, "expect_status": 403, "assert_payload": {"error": "Externally mastered order cannot be modified locally"}},
                ],
                "edges": [
                    {"source": "Role_Admin", "target": "How_AdminForm", "edge_type": "UiActionEdge", "observable_delta": {"role": "status", "contains": "Admin Inventory Panel"}},
                    {"source": "How_CatalogAdd", "target": "How_CartRemove", "edge_type": "UiActionEdge", "rule": "100 >= 50"},
                    {"source": "How_ApiAdd", "target": "How_ApiCheckout", "edge_type": "ApiCallEdge"},
                    {"source": "How_ApiCheckout", "target": "How_ApiGetOrder", "edge_type": "ApiCallEdge"},
                    {"source": "How_ApiGetOrder", "target": "How_OrdersUi", "edge_type": "UiActionEdge"},
                    {"source": "How_ApiAdd", "target": "How_ExtOrderPatch", "edge_type": "ApiCallEdge"},
                ],
            }),
            encoding="utf-8",
        )
        (spec_dir / "what.yaml").write_text(
            yaml.safe_dump({
                "nodes": [
                    {"id": "Req_AdminAddProduct", "type": "Requirement"},
                    {"id": "Req_CartRemove", "type": "Requirement"},
                    {"id": "Req_OrderPersistence", "type": "Requirement"},
                    {"id": "Rule_ExternalReadOnly", "type": "Rule", "mastery": "external", "seed_endpoint": "/api/external/orders"},
                ],
                "edges": [],
                "bindings": [
                    {"what_id": "Req_AdminAddProduct", "how_targets": ["How_AdminForm"], "channel": "ui", "policy": "any_how"},
                    {"what_id": "Req_CartRemove", "how_targets": ["How_CatalogAdd", "How_CartRemove"], "channel": "ui", "policy": "any_how"},
                    {"what_id": "Req_OrderPersistence", "how_targets": ["How_ApiAdd", "How_ApiCheckout", "How_ApiGetOrder", "How_OrdersUi"], "channel": "hybrid", "policy": "any_how"},
                    {"what_id": "Rule_ExternalReadOnly", "how_targets": ["How_ExtOrderPatch"], "channel": "api", "policy": "any_how"},
                ],
            }),
            encoding="utf-8",
        )
        gen_dir = tmp_path / "gen_enhanced"
        assert cli_main(["generate", str(spec_dir), "--out", str(gen_dir), "--strict"]) == 0
        gen_files = sorted(gen_dir.glob("test_svts_*.py"))
        assert gen_files

        browser = playwright.chromium.launch()
        try:
            for gf in gen_files:
                ns: dict = {}
                exec(compile(gf.read_text(encoding="utf-8"), str(gf), "exec"), ns)
                fn = next(v for k, v in ns.items() if k.startswith("test_svts_") and callable(v))
                params = list(inspect.signature(fn).parameters.keys())
                ctx = browser.new_context(base_url=base)
                try:
                    if "page" in params:
                        fn(ctx.new_page())
                    elif "playwright" in params:
                        fn(playwright)
                finally:
                    ctx.close()
        finally:
            browser.close()
    finally:
        server.shutdown()


def test_live_shopping_ui_only_mode_with_what_inputs(playwright: Playwright, tmp_path: Path):
    """Live E2E: 100% UI-only mode (no APIs, no reset_endpoint) using What bindings[].inputs and dynamic_schema on ScreenStates."""
    from symphony_svts.tooling.cli import main as cli_main

    server, port = create_shopping_server(port=0)
    base = f"http://127.0.0.1:{port}"
    try:
        spec_dir = tmp_path / "ui_only_shop"
        spec_dir.mkdir()
        (spec_dir / "how.yaml").write_text(
            yaml.safe_dump({
                "domain": "UiOnlyShopHow",
                "base_url": base,
                "nodes": [
                    {"id": "Role_Admin", "type": "Role", "role": "ADMIN", "login_url": "/login", "login_button": "Sign In as Admin"},
                    {"id": "How_AdminForm", "type": "ScreenState", "route": "/admin", "actor": "ADMIN", "form": {"fields": [{"label": "Product Name", "value": "Default"}, {"label": "Price", "value": "40.00"}], "submit_button": "Add Product"}, "expect_text": "Admin Inventory Panel"},
                    {"id": "How_CatalogAdd", "type": "ScreenState", "route": "/", "click": "Add USB-C Hub to Cart", "expect_text": "USB-C Hub"},
                    {"id": "How_Checkout", "type": "ScreenState", "route": "/checkout", "fill": {"Promo Code": ""}, "click": "Place Order", "expect_text": "Order Checkout"},
                ],
                "edges": [
                    {"source": "Role_Admin", "target": "How_AdminForm", "edge_type": "UiActionEdge", "observable_delta": {"role": "status", "contains": "Admin Inventory Panel"}},
                    {"source": "How_CatalogAdd", "target": "How_Checkout", "edge_type": "UiActionEdge"},
                ],
            }),
            encoding="utf-8",
        )
        (spec_dir / "what.yaml").write_text(
            yaml.safe_dump({
                "nodes": [
                    {"id": "Req_UiAdminDynamic", "type": "Requirement", "dynamic_schema": {"Product Name": "token"}},
                    {"id": "Rule_UiPromoRejected", "type": "Rule"},
                ],
                "edges": [],
                "bindings": [
                    {"what_id": "Req_UiAdminDynamic", "how_targets": ["How_AdminForm"], "channel": "ui", "policy": "any_how"},
                    {"what_id": "Rule_UiPromoRejected", "how_targets": ["How_CatalogAdd", "How_Checkout"], "channel": "ui", "policy": "any_how", "inputs": {"How_Checkout": {"Promo Code": "PROMO10"}}, "invariant": {"expect_alert": "Promo requires subtotal >= $50.00"}},
                ],
            }),
            encoding="utf-8",
        )
        gen_dir = tmp_path / "gen_ui_only"
        assert cli_main(["generate", str(spec_dir), "--out", str(gen_dir), "--strict"]) == 0
        gen_files = sorted(gen_dir.glob("test_svts_*.py"))
        assert gen_files
        for gf in gen_files:
            txt = gf.read_text(encoding="utf-8")
            assert "page.request" not in txt and "api." not in txt

        browser = playwright.chromium.launch()
        try:
            for gf in gen_files:
                ns: dict = {}
                exec(compile(gf.read_text(encoding="utf-8"), str(gf), "exec"), ns)
                fn = next(v for k, v in ns.items() if k.startswith("test_svts_") and callable(v))
                ctx = browser.new_context(base_url=base)
                try:
                    fn(ctx.new_page())
                finally:
                    ctx.close()
        finally:
            browser.close()
    finally:
        server.shutdown()
