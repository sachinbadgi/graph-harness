"""Pytest fixture binding base_url in tests/generated_lending to the live lending_app server."""

from typing import Generator
import urllib.request
import pytest
from lending_app.app import create_lending_server


@pytest.fixture(scope="session")
def base_url() -> Generator[str, None, None]:
    server, port = create_lending_server(port=0)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture(autouse=True)
def _reset_lending_state(base_url: str) -> None:
    urllib.request.urlopen(urllib.request.Request(f"{base_url}/reset", data=b"", method="POST"))
