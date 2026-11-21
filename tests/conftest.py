"""Global pytest fixtures and configuration for graph-harness."""

from typing import Generator
import pytest
from example_app.app import create_app_server


@pytest.fixture(scope="session")
def live_app_url() -> Generator[str, None, None]:
    """Starts the ShopSphere example web app on an ephemeral port for live testing."""
    server, port = create_app_server(port=0)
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
