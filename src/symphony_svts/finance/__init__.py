"""Financial Services Extension Layer for SYMPHONY-SVTS.

Integrates BIAN OpenAPI schemas, ACTUS contract state simulation, and FINOS CDM collateral rules.
"""

from symphony_svts.finance.actus import (
    ActusContractState,
    ActusEventType,
    ActusPAM,
    ActusCLM,
    ContractPerformance,
)
from symphony_svts.finance.cdm import (
    AssetClass,
    CollateralAsset,
    EligibleCollateralSchedule,
    HaircutMatrix,
    CdmCollateralEvaluator,
    MarginStatus,
)

from symphony_svts.finance.bian import (
    BianServiceDomain,
    BianOperation,
    parse_bian_openapi,
    build_bian_scenario_graph,
)

__all__ = [
    "ActusContractState",
    "ActusEventType",
    "ActusPAM",
    "ActusCLM",
    "ContractPerformance",
    "AssetClass",
    "CollateralAsset",
    "EligibleCollateralSchedule",
    "HaircutMatrix",
    "CdmCollateralEvaluator",
    "MarginStatus",
    "BianServiceDomain",
    "BianOperation",
    "parse_bian_openapi",
    "build_bian_scenario_graph",
]
