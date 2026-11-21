"""Lightweight example web application (ShopSphere) for E2E testing.

Uses standard library http.server to provide zero-dependency real-world testing.
Features:
- Semantic W3C accessible UI for Playwright Aria Snapshot matching.
- JSON API endpoints (/api/health, /api/cart, /api/orders).
- Multi-user workflows (Customer dynamic order creation -> Admin order fulfillment).
- 3rd-party external service integration with fault tolerance (online vs offline mock modes).
"""

from http.server import HTTPServer, BaseHTTPRequestHandler
import json
import threading
from urllib.parse import urlparse, parse_qs
from typing import Any, Dict, List, Tuple

ORDERS_STORE: List[Dict[str, Any]] = []

HTML_CATALOG = """<!DOCTYPE html>
<html>
<head><title>ShopSphere</title></head>
<body>
    <h1>ShopSphere Catalog</h1>
    <nav>
        <a href="/login">Sign In</a>
        <a href="/cart">Shopping Cart</a>
    </nav>
    <main>
        <h2>Featured Products</h2>
        <article>
            <h3>Mechanical Keyboard</h3>
            <p>Price: $120.00</p>
            <button>Add to Cart</button>
        </article>
    </main>
</body>
</html>"""

HTML_LOGIN = """<!DOCTYPE html>
<html>
<head><title>Sign In</title></head>
<body>
    <h1>Sign In</h1>
    <form action="/login" method="POST">
        <label for="username">Username</label>
        <input type="text" id="username" name="username" value="user" />
        <label for="password">Password</label>
        <input type="password" id="password" name="password" value="secret" />
        <button type="submit">Continue</button>
    </form>
</body>
</html>"""

HTML_DASHBOARD = """<!DOCTYPE html>
<html>
<head><title>Dashboard</title></head>
<body>
    <h1>User Dashboard</h1>
    <p>Welcome back, user!</p>
    <nav>
        <a href="/checkout">Proceed to Checkout</a>
    </nav>
</body>
</html>"""

HTML_CHECKOUT_GOLD = """<!DOCTYPE html>
<html>
<head><title>Checkout</title></head>
<body>
    <h1>Order Checkout</h1>
    <div role="status" aria-label="Free Shipping">Free Shipping Applied</div>
    <button>Place Order</button>
</body>
</html>"""

HTML_CHECKOUT_STANDARD = """<!DOCTYPE html>
<html>
<head><title>Checkout</title></head>
<body>
    <h1>Order Checkout</h1>
    <button>Place Order</button>
</body>
</html>"""

HTML_ACCESS_DENIED = """<!DOCTYPE html>
<html>
<head><title>Access Denied</title></head>
<body>
    <h1>Access Denied</h1>
    <div role="alert">Access Denied: Admin privileges required. Please sign in.</div>
    <p><a href="/login?redirect=%2Fadmin">Return to Sign In</a></p>
</body>
</html>"""

HTML_PAYMENT = """<!DOCTYPE html>
<html>
<head><title>Checkout Payment</title></head>
<body>
    <h1>Checkout Payment</h1>
    <div id="payment-box">
        <button id="pay-btn" onclick="submitPayment()">Authorize Payment</button>
    </div>
    <script>
    async function submitPayment() {
        const box = document.getElementById('payment-box');
        try {
            const res = await fetch('/api/integrations/payment-charge', {method: 'POST'});
            if (res.ok) {
                box.innerHTML = '<h2>Payment Confirmed</h2><div role="status" aria-label="Payment Status">Payment Successful: Approved</div>';
            } else {
                box.innerHTML = '<h2>Payment Fallback</h2><div role="alert" aria-label="Payment Alert">Payment Gateway Unavailable: Order saved for deferred processing</div>';
            }
        } catch (err) {
            box.innerHTML = '<h2>Payment Fallback</h2><div role="alert" aria-label="Payment Alert">Payment Gateway Unavailable: Order saved for deferred processing</div>';
        }
    }
    </script>
</body>
</html>"""


class ShopSphereHandler(BaseHTTPRequestHandler):
    """HTTP Request handler for the example web app."""

    def log_message(self, format: str, *args) -> None:
        pass  # Suppress console logging during test runs

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        if path == "/":
            self._send_html(HTML_CATALOG)
        elif path == "/login":
            self._send_html(HTML_LOGIN)
        elif path == "/dashboard":
            self._send_html(HTML_DASHBOARD)
        elif path == "/checkout":
            total = float(query.get("total", ["0"])[0])
            tier = query.get("tier", ["standard"])[0]
            if tier == "gold" and total >= 100.0:
                self._send_html(HTML_CHECKOUT_GOLD)
            else:
                self._send_html(HTML_CHECKOUT_STANDARD)
        elif path == "/checkout/pay":
            self._send_html(HTML_PAYMENT)
        elif path == "/admin":
            self._send_html(HTML_ACCESS_DENIED, status=403)
        elif path == "/admin/orders":
            items = "".join([
                f'<li>Order {o["order_id"]} - {o["user_email"]} - ${o["total"]:.2f}</li>'
                for o in ORDERS_STORE
            ]) or '<li>No orders found</li>'
            html = f"""<!DOCTYPE html><html><head><title>Admin Orders</title></head><body><h1>Admin Order Management</h1><main><h2>Recent Orders</h2><ul aria-label="Orders List">{items}</ul></main></body></html>"""
            self._send_html(html)
        elif path == "/api/health":
            self._send_json({"status": "healthy", "service": "shopsphere-api"})
        elif path == "/api/cart":
            self._send_json({"items": [{"id": "item-1", "price": 120.0}], "total": 120.0})
        elif path == "/api/orders":
            self._send_json(ORDERS_STORE)
        else:
            self._send_html("<h1>404 Not Found</h1>", status=404)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/login":
            self.send_response(303)
            self.send_header("Location", "/dashboard")
            self.end_headers()
        elif parsed.path == "/api/orders":
            length = int(self.headers.get("Content-Length", 0))
            payload = json.loads(self.rfile.read(length).decode("utf-8")) if length > 0 else {}
            order_id = payload.get("order_id", f"ORD-{len(ORDERS_STORE) + 1001}")
            order = {
                "order_id": order_id,
                "user_email": payload.get("user_email", "customer@example.com"),
                "total": float(payload.get("total", 120.0)),
                "status": "confirmed",
            }
            ORDERS_STORE.append(order)
            self._send_json(order, status=201)
        elif parsed.path == "/api/integrations/payment-charge":
            # Default un-intercepted server handler (if not mocked by Playwright)
            self._send_json({"status": "succeeded", "charge_id": "ch_default_99"}, status=200)
        else:
            self._send_html("<h1>404 Not Found</h1>", status=404)

    def _send_html(self, content: str, status: int = 200) -> None:
        data = content.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_json(self, payload: Any, status: int = 200) -> None:
        data = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def create_app_server(port: int = 0) -> Tuple[HTTPServer, int]:
    """Creates and starts an ephemeral HTTPServer on a background daemon thread."""
    server = HTTPServer(("127.0.0.1", port), ShopSphereHandler)
    assigned_port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, assigned_port
