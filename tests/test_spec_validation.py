"""Tests validating the real-world ecommerce specification graph."""

from pathlib import Path
import pytest
import yaml

from symphony_svts.graph import build_kg
from symphony_svts.schema import DomainSpec, load_spec_directory, validate_nodes
from symphony_svts.solver import TopologyPattern, sample_topologies, minimize_tests


SPEC_DIR = Path(__file__).parent.parent / "examples" / "shopping"
pytestmark = pytest.mark.skipif(not SPEC_DIR.exists(), reason="examples/shopping lives on dev/shopping-ayurveda")


def test_shopping_spec_schema_and_topologies():
    """Verify that examples/shopping is valid and exercises all 6 SVTS reasoning motifs."""
    assert SPEC_DIR.exists(), f"Specification directory must exist at {SPEC_DIR}"

    # 1. Pydantic schema validation via modular directory loader
    spec = load_spec_directory(str(SPEC_DIR))
    assert spec.domain

    # 2. Build KG and verify DAG
    g = build_kg(spec.nodes, spec.edges)
    assert g.number_of_nodes() >= 6
    assert g.number_of_edges() >= 6

    # 3. Sample all 6 SVTS reasoning topologies
    skeletons = sample_topologies(g)
    discovered_topologies = {skel.topology for skel in skeletons}
    expected_topologies = {
        TopologyPattern.ONE_P,
        TopologyPattern.TWO_P,
        TopologyPattern.THREE_P,
        TopologyPattern.TWO_I,
        TopologyPattern.IP,
        TopologyPattern.PI,
    }
    assert discovered_topologies == expected_topologies, (
        f"examples/shopping must exercise all 6 motifs! Missing: {expected_topologies - discovered_topologies}"
    )

    # 4. Verify test minimization guarantees 100% edge coverage
    minimized = minimize_tests(g, skeletons)
    covered_edges = set().union(*(s.edges for s in minimized))
    assert covered_edges == set(g.edges()), "Minimization must cover 100% of graph edges"


@pytest.mark.parametrize(
    "bad_node,msg",
    [
        ({"id": "ep1", "type": "Endpoint"}, "requires one of"),
        ({"id": "ep2", "type": "ApiEndpointState"}, "requires one of"),
        ({"id": "ext1", "type": "ExternalService"}, "requires one of"),
        ({"id": "q1", "type": "AsyncQueueState"}, "requires one of"),
    ],
)
def test_validate_nodes_rejects_missing_required_fields(bad_node, msg):
    """validate_nodes rejects missing required fields on merged specs."""
    with pytest.raises(ValueError, match=msg):
        validate_nodes([bad_node])


def test_domain_spec_rejects_invalid_http_method():
    """DomainSpec rejects invalid HTTP method names at load time."""
    with pytest.raises(ValueError, match="invalid HTTP method"):
        DomainSpec(domain="Bad", nodes=[{"id": "ep3", "type": "Endpoint", "endpoint": "/x", "method": "pst"}], edges=[])


def test_domain_spec_allows_deferred_endpoint_and_custom_nodes():
    """Deferred endpoints and custom/minimal nodes remain valid without required endpoint fields."""
    spec = DomainSpec(
        domain="ValidEdgeCases",
        nodes=[
            {"id": "dep", "type": "Endpoint", "deferred": True},
            {"id": "ext", "type": "ExternalService", "url": "https://stub.local/api"},
            {"id": "custom", "type": "CustomWidget", "widget_id": "w1"},
        ],
        edges=[],
    )
    validate_nodes(spec.nodes)
    assert len(spec.nodes) == 3
