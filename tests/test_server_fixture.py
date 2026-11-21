"""Tests verifying the app_server pytest fixture automatically serves the live web app."""

import urllib.request
import pytest


def test_app_server_fixture_provides_live_url(live_app_url: str):
    """Verify live_app_url fixture yields active base URL."""
    assert live_app_url.startswith("http://127.0.0.1:")
    with urllib.request.urlopen(f"{live_app_url}/api/health") as res:
        assert res.status == 200
