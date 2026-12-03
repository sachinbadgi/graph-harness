"""Dynamic spec-driven test runner parameterized by pytest_generate_tests (--spec)."""

from typing import Any, Dict
import pytest
from playwright.sync_api import Page, expect

from symphony_svts.codegen import render_skeleton_test


def test_svts_spec_case(svts_case: Dict[str, Any], request: pytest.FixtureRequest) -> None:
    """Executes a synthesized topology skeleton directly in-memory without disk codegen."""
    skel = svts_case["skeleton"]
    spec = svts_case["spec"]
    code = render_skeleton_test(
        skel,
        reset_endpoint=spec.reset_endpoint,
        count=svts_case["count"],
        expect_ok=svts_case["expect_ok"],
        roles=svts_case["roles"],
    )
    if '@pytest.mark.skip(reason="No behavior handler registered")' in code:
        pytest.skip("No behavior handler registered")
    ns: Dict[str, Any] = {"pytest": pytest, "Page": Page, "expect": expect}
    exec(compile(code, f"<svts:{skel.topology.value}:{skel.name}>", "exec"), ns)
    fn = next(v for k, v in ns.items() if k.startswith("test_svts_"))
    args = (
        (request.getfixturevalue("new_context"), request.getfixturevalue("page"))
        if "new_context, page: Page" in code
        else ((request.getfixturevalue("page"),) if "page: Page" in code else ((request.getfixturevalue("playwright"),) if "(playwright)" in code else ()))
    )
    fn(*args)
