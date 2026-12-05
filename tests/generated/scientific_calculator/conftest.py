"""Local conftest for generated scientific_calculator tests."""

import pytest


@pytest.fixture(scope="session")
def base_url() -> str:
    return "http://127.0.0.1:8000"
