"""Deterministic multi-language AST indexing and reverse-engineering utilities."""

from symphony_svts.reverse.bridge import detect_ast_drift, eval_code_coverage, scaffold_from_codebase
from symphony_svts.reverse.emitter import emit_how_specs
from symphony_svts.reverse.extractors import CodeIR, ExtractedFunction, ExtractedModule, ExtractedRoute, ExtractedView, extract_code_ir
from symphony_svts.reverse.indexer import AstIndex, AstUnit, index_repository
from symphony_svts.reverse.unit_codegen import generate_unit_tests

__all__ = [
    "AstIndex",
    "AstUnit",
    "CodeIR",
    "ExtractedFunction",
    "ExtractedModule",
    "ExtractedRoute",
    "detect_ast_drift",
    "emit_how_specs",
    "eval_code_coverage",
    "extract_code_ir",
    "generate_unit_tests",
    "index_repository",
    "scaffold_from_codebase",
]
