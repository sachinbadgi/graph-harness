"""Verification for full-stack commercial lending requirements spec with UI ViewStates."""

from pathlib import Path
import yaml
import pytest

from symphony_svts.schema import DomainSpec
from symphony_svts.graph import build_kg


SPEC_PATH = Path(__file__).parent.parent / "examples" / "commercial_lending_fullstack_spec.yaml"


def test_commercial_lending_fullstack_spec_exists_and_parses():
    """Verify that the full-stack spec exists and parses into DomainSpec."""
    assert SPEC_PATH.exists(), f"Full-stack spec missing: {SPEC_PATH}"

    with open(SPEC_PATH, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    spec = DomainSpec(**data)
    assert spec.domain == "Commercial_Lending_FullStack"
    assert len(spec.nodes) > 0
    assert len(spec.edges) > 0


def test_commercial_lending_fullstack_viewstates_and_aria_snapshots():
    """Verify all ViewState nodes have non-empty aria_snapshot definitions."""
    with open(SPEC_PATH, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    spec = DomainSpec(**data)
    view_states = [n for n in spec.nodes if n.get("type") == "ViewState"]
    assert len(view_states) >= 3, "Expected at least 3 ViewState screens"

    screen_ids = {n["id"] for n in view_states}
    assert "LendingCockpitScreen" in screen_ids
    assert "DisbursedLoanScreen" in screen_ids
    assert "CovenantBreachAlertScreen" in screen_ids
    assert "PledgeCollateralFormScreen" in screen_ids
    assert "CollateralEligibilityRejectionAlertScreen" in screen_ids
    assert "CovenantCuredScreen" in screen_ids

    for node in view_states:
        aria_snapshot = node.get("aria_snapshot") or node.get("properties", {}).get("aria_snapshot")
        assert aria_snapshot is not None and len(aria_snapshot.strip()) > 0, (
            f"Node {node['id']} missing aria_snapshot"
        )
        route = node.get("route") or node.get("properties", {}).get("route")
        assert route is not None, f"Node {node['id']} missing route"


def test_commercial_lending_fullstack_ui_transitions_and_graph():
    """Verify UI transitions connect LendingCockpitScreen -> DisbursedLoanScreen -> CovenantBreachAlertScreen."""
    with open(SPEC_PATH, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    spec = DomainSpec(**data)
    g = build_kg(spec.nodes, spec.edges)

    assert g.has_node("LendingCockpitScreen")
    assert g.has_node("DisbursedLoanScreen")
    assert g.has_node("CovenantBreachAlertScreen")

    assert g.has_edge("LendingCockpitScreen", "DisbursedLoanScreen")
    edge_1 = g.get_edge_data("LendingCockpitScreen", "DisbursedLoanScreen")
    assert edge_1.get("action") in ("POST", "CLICKS_DRAWDOWN")

    assert g.has_edge("DisbursedLoanScreen", "CovenantBreachAlertScreen")
    edge_2 = g.get_edge_data("DisbursedLoanScreen", "CovenantBreachAlertScreen")
    assert edge_2.get("action") in ("POST", "CLICKS_MARKET_SHOCK")


def test_commercial_lending_collateral_creation_spec():
    """Verify full-stack spec contains collateral creation/rejection ViewStates and transition edges."""
    with open(SPEC_PATH, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    spec = DomainSpec(**data)
    g = build_kg(spec.nodes, spec.edges)

    view_states = {n["id"]: n for n in spec.nodes if n.get("type") == "ViewState"}
    for expected_screen in [
        "PledgeCollateralFormScreen",
        "CollateralEligibilityRejectionAlertScreen",
        "CovenantCuredScreen",
    ]:
        assert expected_screen in view_states, f"Missing ViewState: {expected_screen}"
        aria = view_states[expected_screen].get("aria_snapshot") or view_states[expected_screen].get("properties", {}).get("aria_snapshot")
        assert aria and len(aria.strip()) > 0, f"Screen {expected_screen} has empty aria_snapshot"
        assert "route" in view_states[expected_screen] or "route" in view_states[expected_screen].get("properties", {}), f"Screen {expected_screen} missing route"

    assert view_states["CollateralEligibilityRejectionAlertScreen"].get("route") == "/?error=ineligible"
    assert view_states["CovenantCuredScreen"].get("route") == "/?status=cured"
    assert view_states["PledgeCollateralFormScreen"].get("route") in ("/#pledge-collateral", "/")

    # Check UI transition edges
    assert g.has_edge("LendingCockpitScreen", "CollateralEligibilityRejectionAlertScreen"), (
        "Missing transition edge LendingCockpitScreen -> CollateralEligibilityRejectionAlertScreen"
    )
    edge_invalid = g.get_edge_data("LendingCockpitScreen", "CollateralEligibilityRejectionAlertScreen")
    assert edge_invalid.get("action") == "PLEDGES_INVALID_COLLATERAL"

    assert g.has_edge("CovenantBreachAlertScreen", "CovenantCuredScreen"), (
        "Missing transition edge CovenantBreachAlertScreen -> CovenantCuredScreen"
    )
    edge_cured = g.get_edge_data("CovenantBreachAlertScreen", "CovenantCuredScreen")
    assert edge_cured.get("action") == "PLEDGES_CURATIVE_COLLATERAL"


def test_commercial_lending_maker_checker_spec():
    """Verify Maker-Checker roles, dual-control ViewStates, and authentication transitions."""
    with open(SPEC_PATH, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    spec = DomainSpec(**data)
    nodes_by_id = {n["id"]: n for n in spec.nodes}
    g = build_kg(spec.nodes, spec.edges)

    # 1. Role nodes exist in spec: RoleMaker (role: "MAKER"), RoleChecker (role: "CHECKER")
    assert "RoleMaker" in nodes_by_id, "Missing RoleMaker node"
    assert "RoleChecker" in nodes_by_id, "Missing RoleChecker node"
    assert nodes_by_id["RoleMaker"].get("role") == "MAKER" or nodes_by_id["RoleMaker"].get("properties", {}).get("role") == "MAKER"
    assert nodes_by_id["RoleChecker"].get("role") == "CHECKER" or nodes_by_id["RoleChecker"].get("properties", {}).get("role") == "CHECKER"

    # 2. ViewState screens exist:
    # LoginScreen (route: "/login") with non-empty aria_snapshot containing SSO sign-in options.
    assert "LoginScreen" in nodes_by_id, "Missing LoginScreen node"
    login_node = nodes_by_id["LoginScreen"]
    assert login_node.get("type") == "ViewState"
    login_props = login_node.get("properties", {})
    login_route = login_props.get("route") or login_node.get("route")
    assert login_route == "/login"
    login_aria = login_props.get("aria_snapshot") or login_node.get("aria_snapshot")
    assert login_aria and len(login_aria.strip()) > 0
    assert any(term in login_aria.lower() for term in ["sso", "sign in", "login", "maker", "checker"])

    # MakerDashboardScreen (route: "/dashboard") with non-empty aria_snapshot showing Active Role: Maker and proposal controls.
    assert "MakerDashboardScreen" in nodes_by_id, "Missing MakerDashboardScreen node"
    maker_node = nodes_by_id["MakerDashboardScreen"]
    assert maker_node.get("type") == "ViewState"
    maker_props = maker_node.get("properties", {})
    maker_route = maker_props.get("route") or maker_node.get("route")
    assert maker_route == "/dashboard"
    maker_aria = maker_props.get("aria_snapshot") or maker_node.get("aria_snapshot")
    assert maker_aria and len(maker_aria.strip()) > 0
    assert "Maker" in maker_aria
    assert any(term in maker_aria.lower() for term in ["propose", "proposal", "drawdown", "pledge"])

    # CheckerApprovalQueueScreen (route: "/dashboard") with non-empty aria_snapshot showing Active Role: Checker and authorization actions.
    assert "CheckerApprovalQueueScreen" in nodes_by_id, "Missing CheckerApprovalQueueScreen node"
    checker_node = nodes_by_id["CheckerApprovalQueueScreen"]
    assert checker_node.get("type") == "ViewState"
    checker_props = checker_node.get("properties", {})
    checker_route = checker_props.get("route") or checker_node.get("route")
    assert checker_route == "/dashboard"
    checker_aria = checker_props.get("aria_snapshot") or checker_node.get("aria_snapshot")
    assert checker_aria and len(checker_aria.strip()) > 0
    assert "Checker" in checker_aria
    assert any(term in checker_aria.lower() for term in ["authorize", "approval", "approve", "pending"])

    # 3. UI transition edges exist:
    # RoleMaker -> MakerDashboardScreen (action: "AUTHENTICATES")
    assert g.has_edge("RoleMaker", "MakerDashboardScreen"), "Missing edge RoleMaker -> MakerDashboardScreen"
    edge_maker_auth = g.get_edge_data("RoleMaker", "MakerDashboardScreen")
    assert edge_maker_auth.get("action") == "AUTHENTICATES"

    # RoleChecker -> CheckerApprovalQueueScreen (action: "AUTHENTICATES")
    assert g.has_edge("RoleChecker", "CheckerApprovalQueueScreen"), "Missing edge RoleChecker -> CheckerApprovalQueueScreen"
    edge_checker_auth = g.get_edge_data("RoleChecker", "CheckerApprovalQueueScreen")
    assert edge_checker_auth.get("action") == "AUTHENTICATES"

    # MakerDashboardScreen -> CheckerApprovalQueueScreen (action: "SUBMITS_PROPOSAL")
    assert g.has_edge("MakerDashboardScreen", "CheckerApprovalQueueScreen"), "Missing edge MakerDashboardScreen -> CheckerApprovalQueueScreen"
    edge_proposal = g.get_edge_data("MakerDashboardScreen", "CheckerApprovalQueueScreen")
    assert edge_proposal.get("action") == "SUBMITS_PROPOSAL"


