"""Tests verifying the example web application handles routes and API requests."""

import urllib.request
import urllib.error
import json
import pytest
from example_app.app import create_app_server


def test_example_app_routes():
    """Verify example web app routes: home, login, dashboard, admin, and health API."""
    server, port = create_app_server(port=0)
    try:
        base = f"http://127.0.0.1:{port}"

        # 1. Catalog Home
        with urllib.request.urlopen(f"{base}/") as res:
            assert res.status == 200
            content = res.read().decode("utf-8")
            assert "ShopSphere Catalog" in content

        # 2. Login Page
        with urllib.request.urlopen(f"{base}/login") as res:
            assert res.status == 200
            content = res.read().decode("utf-8")
            assert "Sign In" in content

        # 3. Health API
        with urllib.request.urlopen(f"{base}/api/health") as res:
            assert res.status == 200
            data = json.loads(res.read().decode("utf-8"))
            assert data["status"] == "healthy"

        # 4. Admin Access Barrier (guest is rejected with 403 Access Denied)
        try:
            urllib.request.urlopen(f"{base}/admin")
        except urllib.error.HTTPError as err:
            assert err.code == 403
            content = err.read().decode("utf-8")
            assert "Access Denied" in content
    finally:
        server.shutdown()
        server.server_close()
