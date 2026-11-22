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
        props = node.get("properties", {})
        aria_snapshot = props.get("aria_snapshot")
        assert aria_snapshot is not None and len(aria_snapshot.strip()) > 0, (
            f"Node {node['id']} missing aria_snapshot"
        )
        route = props.get("route")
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
        props = view_states[expected_screen].get("properties", {})
        aria = props.get("aria_snapshot")
        assert aria and len(aria.strip()) > 0, f"Screen {expected_screen} has empty aria_snapshot"
        assert "route" in props, f"Screen {expected_screen} missing route"

    assert view_states["CollateralEligibilityRejectionAlertScreen"]["properties"]["route"] == "/?error=ineligible"
    assert view_states["CovenantCuredScreen"]["properties"]["route"] == "/?status=cured"
    assert view_states["PledgeCollateralFormScreen"]["properties"]["route"] in ("/#pledge-collateral", "/")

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

