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
from symphony_svts.finance.fibo import (
    FiboOntologyIndex,
    parse_fibo_rdf,
    load_fibo_directory,
    validate_fibo_ref,
)

from symphony_svts.finance.dispatcher import (
    FinancialStandardDispatcher,
    FinancialInvariantComposer,
    StandardType,
    ConvergenceGateResult,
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
    "FiboOntologyIndex",
    "parse_fibo_rdf",
    "load_fibo_directory",
    "validate_fibo_ref",
    "FinancialStandardDispatcher",
    "FinancialInvariantComposer",
    "StandardType",
    "ConvergenceGateResult",
]
