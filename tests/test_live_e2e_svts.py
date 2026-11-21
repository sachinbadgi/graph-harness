"""Live End-to-End verification of SYMPHONY-SVTS against the real-world ShopSphere app.

Executes all 6 reasoning topologies live in Chromium via Playwright:
- 1p: Atomic catalog inspection with W3C Aria Snapshot.
- 2p: Login view inspection.
- 2i: Conjunctive gate verification (Gold tier AND total >= $100).
- pi: Security barrier verification (Access Denied alert).
- API: Native Playwright APIRequestContext calls (/api/health, /api/cart).
- Boundary: Deterministic value checking at $100.00 threshold.
"""

from pathlib import Path
import pytest
from playwright.sync_api import Page, expect


SPEC_FILE = Path(__file__).parent.parent / "examples" / "ecommerce_spec.yaml"


def test_live_1p_catalog_aria_snapshot(page: Page, live_app_url: str):
    """1p: Atomic single projection - verifies accessible catalog tree via Aria Snapshot."""
    page.goto(f"{live_app_url}/")

    # Native Playwright Aria Snapshot matching - 0 lines of custom locators
    expect(page.locator("body")).to_match_aria_snapshot("""
      - heading "ShopSphere Catalog" [level=1]
      - navigation:
        - link "Sign In":
          - /url: /login
        - link "Shopping Cart":
          - /url: /cart
      - main:
        - heading "Featured Products" [level=2]
        - article:
          - heading "Mechanical Keyboard" [level=3]
          - paragraph: "Price: $120.00"
          - button "Add to Cart"
    """)


def test_live_2p_login_form_aria_snapshot(page: Page, live_app_url: str):
    """2p: Two-hop flow step - verifies accessible login view."""
    page.goto(f"{live_app_url}/login")

    expect(page.locator("body")).to_match_aria_snapshot("""
      - heading "Sign In" [level=1]
      - textbox "Username"
      - textbox "Password"
      - button "Continue"
    """)


def test_live_2i_conjunctive_gate_free_shipping(page: Page, live_app_url: str):
    """2i: Two-way intersection - Gold Tier AND Cart >= $100 unlocks Free Shipping."""
    # Condition A: Gold Tier with total $120.00 -> Free Shipping status visible
    page.goto(f"{live_app_url}/checkout?tier=gold&total=120.0")
    expect(page.locator("body")).to_match_aria_snapshot("""
      - heading "Order Checkout" [level=1]
      - status "Free Shipping"
      - button "Place Order"
    """)

    # Condition B: Standard Tier with total $120.00 -> Free Shipping NOT present
    page.goto(f"{live_app_url}/checkout?tier=standard&total=120.0")
    expect(page.locator("body")).to_match_aria_snapshot("""
      - heading "Order Checkout" [level=1]
      - button "Place Order"
    """)


def test_live_pi_security_barrier_access_denied(page: Page, live_app_url: str):
    """pi: Security barrier / negation - Guest accessing /admin is blocked with 403."""
    response = page.goto(f"{live_app_url}/admin")
    assert response.status == 403

    expect(page.locator("body")).to_match_aria_snapshot("""
      - heading "Access Denied" [level=1]
      - alert: "Access Denied: Admin privileges required. Please sign in."
      - paragraph:
        - link "Return to Sign In":
          - /url: /login?redirect=%2Fadmin
    """)


def test_live_api_health_and_cart_endpoints(page: Page, live_app_url: str):
    """Native Playwright API verification: /api/health and /api/cart."""
    # 1. Health check
    res_health = page.request.get(f"{live_app_url}/api/health")
    expect(res_health).to_be_ok()
    assert res_health.json()["status"] == "healthy"

    # 2. Cart check
    res_cart = page.request.get(f"{live_app_url}/api/cart")
    expect(res_cart).to_be_ok()
    assert res_cart.json()["total"] == 120.0


@pytest.mark.parametrize(
    "cart_total, should_have_free_shipping",
    [
        (0.0, False),
        (99.99, False),   # boundary - epsilon
        (100.0, True),    # exact boundary
        (100.01, True),   # boundary + epsilon
        (500.0, True),    # max range
    ],
)
def test_live_boundary_values_at_threshold(
    page: Page,
    live_app_url: str,
    cart_total: float,
    should_have_free_shipping: bool,
):
    """Boundary checking around the $100.00 free shipping threshold."""
    page.goto(f"{live_app_url}/checkout?tier=gold&total={cart_total}")
    if should_have_free_shipping:
        expect(page.get_by_role("status")).to_be_visible()
    else:
        expect(page.get_by_role("status")).not_to_be_visible()
