"""Zero-dependency HTML-based online shopping website using stdlib http.server.

Supports:
- HTML pages: Catalog (/), Login (/login), Cart (/cart), Checkout (/checkout), Admin (/admin)
- JSON/form APIs: /api/products, /api/cart, /api/cart/add, /api/cart/clear, /api/checkout,
  /api/admin/products, /reset
- Role-based session cookies: CUSTOMER, GOLD, ADMIN
- Business rules: Free shipping for GOLD or subtotal >= $100; 10% GOLD discount;
  minimum $10 promo order; ADMIN-only product management (403 for others).
"""

import html
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse
import urllib.request


DEFAULT_PRODUCTS: List[Dict[str, Any]] = [
    {"id": "kb-01", "name": "Mechanical Keyboard", "price": 120.0},
    {"id": "hub-02", "name": "USB-C Hub", "price": 45.0},
    {"id": "mat-03", "name": "Desk Mat", "price": 30.0},
    {"id": "ms-04", "name": "Wireless Mouse", "price": 59.0},
    {"id": "hd-05", "name": "Noise-Cancelling Headset", "price": 199.0},
    {"id": "st-06", "name": "Laptop Stand", "price": 39.0},
    {"id": "lp-07", "name": "Monitor Light Bar", "price": 65.0},
]


class ShoppingAppModel:
    """In-memory state for products, per-session carts, orders, and roles."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.products: List[Dict[str, Any]] = [dict(p) for p in DEFAULT_PRODUCTS]
        self.sessions: Dict[str, str] = {}
        self.carts: Dict[str, List[Dict[str, Any]]] = {}
        self.orders: List[Dict[str, Any]] = []
        self.external_orders: Dict[str, Dict[str, Any]] = {}
        self.jobs: Dict[str, int] = {}
        self._session_seq = 0

    def create_session(self, role: str) -> str:
        self._session_seq += 1
        sid = f"sess-{self._session_seq}"
        self.sessions[sid] = role.upper()
        self.carts.setdefault(sid, [])
        return sid

    def get_role(self, sid: Optional[str]) -> str:
        if not sid:
            return "CUSTOMER"
        return self.sessions.get(sid, "CUSTOMER")

    def get_cart(self, sid: str) -> List[Dict[str, Any]]:
        return self.carts.setdefault(sid, [])

    def add_to_cart(self, sid: str, product_id: str, qty: int = 1) -> Optional[Dict[str, Any]]:
        prod = next((p for p in self.products if p["id"] == product_id), None)
        if not prod:
            return None
        cart = self.get_cart(sid)
        for item in cart:
            if item["id"] == product_id:
                item["qty"] += qty
                return item
        entry = {"id": prod["id"], "name": prod["name"], "price": prod["price"], "qty": qty}
        cart.append(entry)
        return entry

    def remove_from_cart(self, sid: str, product_id: str) -> None:
        self.carts[sid] = [i for i in self.get_cart(sid) if i["id"] != product_id]

    def cart_summary(self, sid: str, role: str) -> Dict[str, Any]:
        cart = self.get_cart(sid)
        subtotal = round(sum(i["price"] * i["qty"] for i in cart), 2)
        discount_pct = 10 if role == "GOLD" else 0
        discount = round(subtotal * discount_pct / 100.0, 2)
        after_discount = round(subtotal - discount, 2)
        free_shipping = (role == "GOLD") or (subtotal >= 100.0)
        shipping = 0.0 if (free_shipping or subtotal == 0.0) else 10.0
        total = round(after_discount + shipping, 2)
        return {
            "items": list(cart),
            "item_count": sum(i["qty"] for i in cart),
            "subtotal": subtotal,
            "discount_pct": discount_pct,
            "discount": discount,
            "free_shipping": free_shipping,
            "shipping": shipping,
            "total": total,
            "role": role,
            "meta": {"currency": "USD", "store": "ShopSphere"},
        }

    def place_order(self, sid: str, role: str, promo_code: str = "") -> Tuple[int, Dict[str, Any]]:
        summary = self.cart_summary(sid, role)
        if summary["item_count"] == 0:
            return 409, {"error": "Cart is empty"}
        if promo_code.upper() == "PROMO10" and summary["subtotal"] < 50.0:
            return 400, {"error": "Promo requires subtotal >= $50.00"}
        order = {
            "order_id": f"ORD-{len(self.orders) + 1:04d}",
            "status": "CONFIRMED",
            **summary,
        }
        self.orders.append(order)
        self.carts[sid] = []
        return 200, order


def _page_shell(title: str, role: str, cart_count: int, body: str) -> bytes:
    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>{html.escape(title)} - ShopSphere</title>
</head>
<body>
  <header>
    <h1>{html.escape(title)}</h1>
    <p>Active Role: {html.escape(role)}</p>
    <nav aria-label="Main Navigation">
      <a href="/">Catalog</a> |
      <a href="/login">Sign In</a> |
      <a href="/cart">Shopping Cart ({cart_count})</a> |
      <a href="/checkout">Checkout</a> |
      <a href="/orders">Orders</a> |
      <a href="/admin">Admin</a>
    </nav>
  </header>
  <main>
    {body}
  </main>
</body>
</html>"""
    return doc.encode("utf-8")


def create_shopping_server(port: int = 0, external_quote_url: Optional[str] = None) -> Tuple[ThreadingHTTPServer, int]:
    """Starts the shopping website HTTP server on an ephemeral or given port."""
    model = ShoppingAppModel()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _get_sid_and_role(self) -> Tuple[str, str, Optional[str]]:
            cookie_hdr = self.headers.get("Cookie", "")
            sid = None
            for part in cookie_hdr.split(";"):
                k, _, v = part.strip().partition("=")
                if k == "sid" and v:
                    sid = v
                    break
            new_cookie = None
            if not sid or sid not in model.sessions:
                sid = model.create_session("CUSTOMER")
                new_cookie = f"sid={sid}; Path=/"
            return sid, model.get_role(sid), new_cookie

        def _read_body_params(self) -> Dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0") or 0)
            raw = self.rfile.read(length).decode("utf-8") if length > 0 else ""
            ctype = self.headers.get("Content-Type", "")
            if "application/json" in ctype and raw:
                return json.loads(raw)
            parsed = parse_qs(raw)
            return {k: v[0] for k, v in parsed.items()}

        def _send_html(self, status: int, content: bytes, set_cookie: Optional[str] = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            if set_cookie:
                self.send_header("Set-Cookie", set_cookie)
            self.end_headers()
            self.wfile.write(content)

        def _send_json(self, status: int, payload: Any, set_cookie: Optional[str] = None) -> None:
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            if set_cookie:
                self.send_header("Set-Cookie", set_cookie)
            self.end_headers()
            self.wfile.write(raw)

        def _redirect(self, location: str, set_cookie: Optional[str] = None) -> None:
            self.send_response(303)
            self.send_header("Location", location)
            if set_cookie:
                self.send_header("Set-Cookie", set_cookie)
            self.end_headers()

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            sid, role, new_cookie = self._get_sid_and_role()
            summary = model.cart_summary(sid, role)

            if path == "/":
                items_html = "\n".join(
                    f"""<article>
                      <h3>{html.escape(p['name'])}</h3>
                      <p>Price: ${p['price']:.2f}</p>
                      <form method="post" action="/cart/add">
                        <input type="hidden" name="product_id" value="{html.escape(p['id'])}" />
                        <button type="submit">Add {html.escape(p['name'])} to Cart</button>
                      </form>
                    </article>"""
                    for p in model.products
                )
                body = (
                    '<h2>Featured Products</h2>'
                    '<p id="catalog-status">Catalog Ready</p>'
                    '<label for="currency-select">Currency</label>'
                    '<select id="currency-select" name="currency"><option value="USD">USD</option><option value="EUR">EUR</option></select>'
                    f'{items_html}'
                )
                self._send_html(200, _page_shell("ShopSphere Catalog", role, summary["item_count"], body), new_cookie)
                return

            if path == "/login":
                body = """
                <form method="post" action="/login">
                  <button type="submit" name="role" value="CUSTOMER">Sign In as Customer</button>
                  <button type="submit" name="role" value="GOLD">Sign In as Gold Member</button>
                  <button type="submit" name="role" value="ADMIN">Sign In as Admin</button>
                </form>"""
                self._send_html(200, _page_shell("Sign In", role, summary["item_count"], body), new_cookie)
                return

            if path == "/cart":
                if not summary["items"]:
                    rows = "<p>Your cart is empty.</p>"
                else:
                    lis = "".join(
                        f'<li>{html.escape(i["name"])} x{i["qty"]} - ${i["price"] * i["qty"]:.2f} '
                        f'<form method="post" action="/cart/remove" style="display:inline">'
                        f'<input type="hidden" name="product_id" value="{html.escape(i["id"])}" />'
                        f'<button type="submit">Remove</button></form></li>'
                        for i in summary["items"]
                    )
                    rows = f"<ul>{lis}</ul><p>Subtotal: ${summary['subtotal']:.2f}</p><a href=\"/checkout\">Proceed to Checkout</a>"
                self._send_html(200, _page_shell("Shopping Cart", role, summary["item_count"], rows), new_cookie)
                return

            if path == "/orders":
                if not model.orders:
                    body = "<p>No orders yet.</p>"
                else:
                    lis = "".join(f'<li>{html.escape(o["order_id"])} - {html.escape(o["status"])} - Total: ${o["total"]:.2f}</li>' for o in model.orders)
                    body = f"<ul>{lis}</ul>"
                self._send_html(200, _page_shell("Order History", role, summary["item_count"], body), new_cookie)
                return

            if path == "/checkout":
                ship_txt = "Free Shipping" if summary["free_shipping"] else f"Shipping: ${summary['shipping']:.2f}"
                disc_txt = f"Gold Discount: {summary['discount_pct']}%" if summary["discount_pct"] else "Standard Pricing"
                body = f"""
                <div role="status">{html.escape(ship_txt)} | {html.escape(disc_txt)} | Total: ${summary['total']:.2f}</div>
                <form method="post" action="/checkout">
                  <label for="promo_code">Promo Code</label>
                  <input id="promo_code" name="promo_code" type="text" value="" />
                  <button type="submit">Place Order</button>
                </form>"""
                self._send_html(200, _page_shell("Order Checkout", role, summary["item_count"], body), new_cookie)
                return

            if path == "/admin":
                if role != "ADMIN":
                    body = '<div role="alert">Access Denied: Admin privileges required.</div>'
                    self._send_html(403, _page_shell("Access Denied", role, summary["item_count"], body), new_cookie)
                    return
                plist = "".join(f'<li>{html.escape(p["name"])} - ${p["price"]:.2f}</li>' for p in model.products)
                body = (
                    '<div role="status">Admin Inventory Panel</div>'
                    '<form method="post" action="/admin/products">'
                    '<label for="prod_name">Product Name</label><input id="prod_name" name="name" type="text" required />'
                    '<label for="prod_price">Price</label><input id="prod_price" name="price" type="number" step="0.01" required />'
                    '<button type="submit">Add Product</button></form>'
                    f'<ul>{plist}</ul>'
                )
                self._send_html(200, _page_shell("Admin Panel", role, summary["item_count"], body), new_cookie)
                return

            if path == "/api/orders":
                self._send_json(200, {"orders": model.orders}, new_cookie)
                return

            if path.startswith("/api/orders/"):
                oid = path.split("/api/orders/", 1)[1]
                order = next((o for o in model.orders if o["order_id"] == oid), None)
                self._send_json(200 if order else 404, order or {"error": "Order not found"}, new_cookie)
                return

            if path == "/api/products":
                self._send_json(200, {"products": model.products}, new_cookie)
                return

            if path == "/api/cart":
                self._send_json(200, summary, new_cookie)
                return

            if path.startswith("/api/jobs/"):
                jid = path.split("/api/jobs/", 1)[1]
                if jid not in model.jobs:
                    self._send_json(404, {"error": "Job not found"}, new_cookie)
                    return
                model.jobs[jid] += 1
                state = "completed" if model.jobs[jid] >= 2 else "pending"
                self._send_json(200, {"job_id": jid, "status": state}, new_cookie)
                return

            self._send_json(404, {"error": "Not found"}, new_cookie)

        def do_POST(self) -> None:
            path = urlparse(self.path).path
            if path == "/reset":
                model.reset()
                self._send_json(200, {"status": "reset"})
                return

            sid, role, new_cookie = self._get_sid_and_role()
            params = self._read_body_params()

            if path == "/login":
                chosen = str(params.get("role", "CUSTOMER")).upper()
                if chosen not in ("CUSTOMER", "GOLD", "ADMIN"):
                    chosen = "CUSTOMER"
                model.sessions[sid] = chosen
                if "application/json" in self.headers.get("Content-Type", ""):
                    self._send_json(200, {"role": chosen}, new_cookie)
                else:
                    self._redirect("/", new_cookie)
                return

            if path == "/cart/add":
                pid = str(params.get("product_id", "kb-01"))
                qty = int(params.get("qty", 1))
                model.add_to_cart(sid, pid, qty)
                self._redirect("/cart", new_cookie)
                return

            if path == "/cart/remove":
                model.remove_from_cart(sid, str(params.get("product_id", "")))
                self._redirect("/cart", new_cookie)
                return

            if path == "/checkout":
                promo = str(params.get("promo_code", ""))
                status, payload = model.place_order(sid, role, promo)
                if status != 200:
                    body = f'<div role="alert">{html.escape(payload["error"])}</div>'
                    self._send_html(status, _page_shell("Order Checkout", role, 0, body), new_cookie)
                    return
                item_names = ", ".join(i["name"] for i in payload["items"])
                body = f'<div role="status">Order Confirmed: {html.escape(payload["order_id"])} | Items: {html.escape(item_names)} | Free Shipping: {payload["free_shipping"]} | Total: ${payload["total"]:.2f}</div>'
                self._send_html(200, _page_shell("Order Confirmed", role, 0, body), new_cookie)
                return

            if path == "/api/cart/add":
                pid = str(params.get("product_id", "kb-01"))
                qty = int(params.get("qty", 1))
                item = model.add_to_cart(sid, pid, qty)
                if not item:
                    self._send_json(404, {"error": "Unknown product"}, new_cookie)
                    return
                self._send_json(200, model.cart_summary(sid, role), new_cookie)
                return

            if path == "/api/cart/clear":
                model.carts[sid] = []
                self._send_json(200, model.cart_summary(sid, role), new_cookie)
                return

            if path == "/api/cart/remove":
                model.remove_from_cart(sid, str(params.get("product_id", "")))
                self._send_json(200, model.cart_summary(sid, role), new_cookie)
                return

            if path == "/api/checkout":
                promo = str(params.get("promo_code", ""))
                status, payload = model.place_order(sid, role, promo)
                self._send_json(status, payload, new_cookie)
                return

            if path == "/api/admin/products":
                if role != "ADMIN":
                    self._send_json(403, {"error": "Admin privileges required"}, new_cookie)
                    return
                new_p = {
                    "id": str(params.get("id", f"item-{len(model.products) + 1}")),
                    "name": str(params.get("name", "New Item")),
                    "price": float(params.get("price", 25.0)),
                }
                model.products.append(new_p)
                self._send_json(201, new_p, new_cookie)
                return

            if path == "/admin/products":
                if role != "ADMIN":
                    self._send_html(403, _page_shell("Access Denied", role, summary["item_count"], '<div role="alert">Access Denied: Admin privileges required.</div>'), new_cookie)
                    return
                model.products.append({
                    "id": f"item-{len(model.products) + 1}",
                    "name": str(params.get("name", "New Item")),
                    "price": float(params.get("price", 25.0)),
                })
                self._redirect("/admin", new_cookie)
                return

            if path == "/api/external/orders":
                quote = {"price": 0.0}
                if external_quote_url:
                    with urllib.request.urlopen(f"{external_quote_url}/ext/quote", timeout=3) as resp:
                        quote = json.loads(resp.read().decode("utf-8"))
                jid = f"job-{len(model.jobs) + 1}"
                model.jobs[jid] = 0
                oid = str(params.get("order_id") or jid)
                ext = {"job_id": jid, "order_id": oid, "customer_email": params.get("customer_email"), "quote": quote}
                model.external_orders[oid] = ext
                self._send_json(201, ext, new_cookie)
                return

            self._send_json(404, {"error": "Not found"}, new_cookie)

        def do_PATCH(self) -> None:
            path = urlparse(self.path).path
            sid, role, new_cookie = self._get_sid_and_role()
            if path.startswith("/api/external/orders/"):
                self._send_json(403, {"error": "Externally mastered order cannot be modified locally"}, new_cookie)
                return
            self._send_json(404, {"error": "Not found"}, new_cookie)

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    actual_port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, actual_port
