"""Tests demonstrating 3rd-party integration testing (available vs unavailable)
and dynamic test data generation across multi-stage user journeys.
"""

from playwright.sync_api import Browser, Page, expect
import pytest

from symphony_svts.behavior import get_node_behavior
from symphony_svts.codegen import generate_dynamic_data


def test_external_integration_when_service_available(page: Page):
    """Demonstrates testing 3rd-party integration when external app is AVAILABLE (200 OK)."""
    # 1. Playwright intercepts external integration and fulfills successfully
    page.route(
        "**/api/integrations/payment-charge",
        lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body='{"status": "succeeded", "charge_id": "ch_mock_live_99"}',
        ),
    )

    page.goto("/checkout/pay")
    page.click("button:has-text('Authorize Payment')")

    # 2. Assert semantic accessible UI confirms payment approval
    expect(page.locator("#payment-box")).to_match_aria_snapshot("""
        - heading "Payment Confirmed" [level=2]
        - status "Payment Status"
    """)


def test_external_integration_when_service_unavailable(page: Page):
    """Demonstrates testing 3rd-party integration when external app is UNAVAILABLE / OFFLINE (503 Service Unavailable)."""
    # 1. Playwright intercepts external integration and simulates outage / circuit-break
    page.route(
        "**/api/integrations/payment-charge",
        lambda route: route.fulfill(
            status=503,
            content_type="application/json",
            body='{"error": "Payment Gateway Down: Connection Refused"}',
        ),
    )

    page.goto("/checkout/pay")
    page.click("button:has-text('Authorize Payment')")

    # 2. Assert semantic accessible UI displays graceful degradation alert
    expect(page.locator("#payment-box")).to_match_aria_snapshot("""
        - heading "Payment Fallback" [level=2]
        - alert "Payment Alert"
    """)


def test_dynamic_data_generation_multi_stage_multi_user_journey(browser: Browser, base_url: str):
    """Demonstrates dynamic test data generation across multi-stage journeys involving multiple users:
    - Stage 1: Customer dynamically generates order data (UUID order ID, dynamic email) and places order.
    - Stage 2: Admin in separate browser context inspects and verifies customer's dynamic order via Aria Snapshot.
    """
    # 1. Dynamically generate test data for this journey instance using generic generator
    dynamic_order = generate_dynamic_data({"order_id": "token", "user_email": "email"})
    order_id = dynamic_order["order_id"]
    customer_email = dynamic_order["user_email"]
    total_amount = 120.0

    # STAGE 1: Customer User Context
    customer_context = browser.new_context(base_url=base_url)
    customer_page = customer_context.new_page()

    # Customer places order via API / frontend
    create_res = customer_page.request.post(
        "/api/orders",
        data={
            "order_id": order_id,
            "user_email": customer_email,
            "total": total_amount,
        },
    )
    expect(create_res).to_be_ok()
    res_json = create_res.json()
    assert res_json["order_id"] == order_id
    assert res_json["status"] == "confirmed"
    customer_context.close()

    # STAGE 2: Admin User Context (Multi-User Stage Hand-off)
    admin_context = browser.new_context(base_url=base_url)
    admin_page = admin_context.new_page()

    admin_page.goto("/admin/orders")

    # Verify that Admin dashboard accurately displays Customer's dynamic order
    expect(admin_page.locator("body")).to_match_aria_snapshot(f"""
        - heading "Admin Order Management" [level=1]
        - main:
          - heading "Recent Orders" [level=2]
          - list "Orders List":
            - listitem: "Order {order_id} - {customer_email} - ${total_amount:.2f}"
    """)
    admin_context.close()


def test_behavior_registry_external_service_node_codegen():
    """Verifies ExternalService node behavior compiles to native page.route statements."""
    node_online = {
        "id": "service_stripe",
        "type": "ExternalService",
        "intercept_url": "**/api/v1/charges",
        "mode": "online",
    }
    code_online = get_node_behavior(node_online)
    assert 'page.route("**/api/v1/charges"' in code_online
    assert "status=200" in code_online

    node_offline = {
        "id": "service_stripe_down",
        "type": "ExternalService",
        "intercept_url": "**/api/v1/charges",
        "mode": "offline",
    }
    code_offline = get_node_behavior(node_offline)
    assert 'page.route("**/api/v1/charges"' in code_offline
    assert "status=503" in code_offline
