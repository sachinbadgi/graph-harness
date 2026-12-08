"""Local pytest fixtures for the generated Ayurveda E2E test suite."""

import http.client
import json
from typing import Generator

import pytest

from ayurveda_app.app import create_app


@pytest.fixture(scope="session", autouse=True)
def ayurveda_app_server() -> Generator[str, None, None]:
    """Starts the Ayurveda HTTP server on port 8030 for generated tests."""
    srv = create_app(host="127.0.0.1", port=8030, db_path=":memory:")
    port = srv.server_address[1]
    url = f"http://127.0.0.1:{port}"
    # Stage one initial triple so 1p tests starting at approve/reject have triple_id=1.
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request(
        "POST",
        "/api/sanskrit/ingest",
        body=json.dumps({
            "text": "हरिद्रा कटुतिक्तोष्णा कफपित्तहरा",
            "corpus": "charaka",
            "section": "sutra",
            "verse": "1.1",
        }).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Role": "Scholar"},
    )
    resp = conn.getresponse()
    assert resp.status == 200
    resp.read()
    conn.close()
    try:
        yield url
    finally:
        srv.shutdown()
        srv.server_close()


@pytest.fixture(scope="session")
def base_url(ayurveda_app_server: str) -> str:
    """Overrides root base_url so generated Ayurveda tests hit ayurveda_app."""
    return ayurveda_app_server
