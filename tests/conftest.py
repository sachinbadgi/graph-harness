"""Global pytest fixtures and configuration for graph-harness."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Generator
import pytest

_ORDERS: list[dict] = []

_CHECKOUT_HTML = b"""<!DOCTYPE html><html><body>
<div id="payment-box">
  <button onclick="authorize()">Authorize Payment</button>
  <div id="status"></div>
</div>
<script>
async function authorize() {
  const res = await fetch('/api/integrations/payment-charge', {method: 'POST'});
  const box = document.getElementById('payment-box');
  if (res.ok) {
    box.innerHTML = '<h2>Payment Confirmed</h2><div role="status" aria-label="Payment Status">Succeeded</div>';
  } else {
    box.innerHTML = '<h2>Payment Fallback</h2><div role="alert" aria-label="Payment Alert">Unavailable</div>';
  }
}
</script>
</body></html>"""


class _TestFixtureHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/api/health":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"status":"ok"}')
            return
        if self.path == "/checkout/pay":
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(_CHECKOUT_HTML)
            return
        if self.path == "/admin/orders":
            items = "".join(
                f"<li>Order {o['order_id']} - {o['user_email']} - ${float(o['total']):.2f}</li>"
                for o in _ORDERS
            )
            html = (
                "<!DOCTYPE html><html><body>"
                "<h1>Admin Order Management</h1>"
                "<main><h2>Recent Orders</h2>"
                f'<ul aria-label="Orders List">{items}</ul>'
                "</main></body></html>"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(html)
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        if self.path == "/api/orders":
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length) or b"{}")
            _ORDERS.append(payload)
            body = json.dumps({"order_id": payload.get("order_id"), "status": "confirmed"}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()

    def log_message(self, format, *args):
        return


@pytest.fixture(scope="session")
def live_app_url() -> Generator[str, None, None]:
    """Starts a lightweight HTTP server on an ephemeral port for fixture and integration tests."""
    _ORDERS.clear()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _TestFixtureHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{port}"
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture(scope="session")
def base_url(live_app_url: str) -> str:
    """Configures pytest-playwright base_url to match the live app server."""
    return live_app_url
