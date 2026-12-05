"""Local pytest fixtures for the standalone Corporate Credit API experiment."""

from typing import Generator
import pytest

from credit_app.app import create_app_server


@pytest.fixture(scope="session", autouse=True)
def credit_app_server() -> Generator[str, None, None]:
    """Starts the API-only corporate credit server on port 8010 for generated tests."""
    server, port = create_app_server(port=8010)
    url = f"http://127.0.0.1:{port}"
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture(scope="session")
def base_url(credit_app_server: str) -> str:
    """Overrides root base_url so generated credit tests hit credit_app."""
    return credit_app_server
