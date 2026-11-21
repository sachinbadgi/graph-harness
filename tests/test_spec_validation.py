"""Tests validating the real-world ecommerce specification graph."""

from pathlib import Path
import pytest
import yaml

from symphony_svts.graph import build_kg
from symphony_svts.schema import DomainSpec
from symphony_svts.solver import TopologyPattern, sample_topologies, minimize_tests


SPEC_PATH = Path(__file__).parent.parent / "examples" / "ecommerce_spec.yaml"


def test_ecommerce_spec_schema_and_topologies():
    """Verify that ecommerce_spec.yaml is valid and exercises all 6 SVTS reasoning motifs."""
    assert SPEC_PATH.exists(), f"Specification file must exist at {SPEC_PATH}"

    with open(SPEC_PATH, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    # 1. Pydantic schema validation
    spec = DomainSpec(**data)
    assert spec.domain == "ShopSphere"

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
        f"ecommerce_spec.yaml must exercise all 6 motifs! Missing: {expected_topologies - discovered_topologies}"
    )

    # 4. Verify test minimization guarantees 100% edge coverage
    minimized = minimize_tests(g, skeletons)
    covered_edges = set().union(*(s.edges for s in minimized))
    assert covered_edges == set(g.edges()), "Minimization must cover 100% of graph edges"
