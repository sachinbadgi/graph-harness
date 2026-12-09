"""Deterministic tree-sitter AST span indexer for Python and Java codebases."""

from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple
from pydantic import BaseModel, Field
from tree_sitter import Language, Node, Parser
import tree_sitter_html
import tree_sitter_java
import tree_sitter_javascript
import tree_sitter_python

_SKIP_DIRS: Set[str] = {".git", ".venv", "venv", "node_modules", "__pycache__", "build", "dist", "target", ".pytest_cache"}
_EXT_TO_LANG: Dict[str, str] = {".py": "python", ".java": "java", ".js": "javascript", ".jsx": "javascript", ".mjs": "javascript", ".html": "html"}
_PARSERS: Dict[str, Parser] = {
    "python": Parser(Language(tree_sitter_python.language())),
    "java": Parser(Language(tree_sitter_java.language())),
    "javascript": Parser(Language(tree_sitter_javascript.language())),
    "html": Parser(Language(tree_sitter_html.language())),
}
_HTML_UI_TAGS: Set[str] = {"form", "button", "a", "input", "select", "textarea", "dialog", "nav", "section"}

_KIND_MAP: Dict[str, Tuple[str, Optional[str]]] = {
    "module": ("module", None),
    "program": ("module", None),
    "document": ("module", None),
    "class_definition": ("class", None),
    "class_declaration": ("class", None),
    "interface_declaration": ("class", None),
    "enum_declaration": ("class", None),
    "function_definition": ("function", None),
    "function_declaration": ("function", None),
    "method_definition": ("function", None),
    "arrow_function": ("function", None),
    "method_declaration": ("function", None),
    "constructor_declaration": ("function", None),
    "if_statement": ("branch", None),
    "elif_clause": ("branch", None),
    "else_clause": ("branch", None),
    "match_statement": ("branch", None),
    "switch_expression": ("branch", None),
    "switch_statement": ("branch", None),
    "try_statement": ("branch", None),
    "except_clause": ("branch", None),
    "catch_clause": ("branch", None),
    "raise_statement": ("branch", None),
    "throw_statement": ("branch", None),
    "call": ("call", None),
    "call_expression": ("call", None),
    "method_invocation": ("call", None),
    "comment": ("ignored", "comment"),
    "line_comment": ("ignored", "comment"),
    "block_comment": ("ignored", "comment"),
    "doctype": ("ignored", "doctype"),
    "import_statement": ("ignored", "import"),
    "import_from_statement": ("ignored", "import"),
    "import_declaration": ("ignored", "import"),
    "package_declaration": ("ignored", "package"),
}


class AstUnit(BaseModel):
    """Single cataloged AST span unit with provenance and parent scope."""

    ast_id: str
    file: str
    language: str
    kind: str
    name: str
    node_type: str
    start_line: int
    end_line: int
    start_byte: int
    end_byte: int
    parent_id: Optional[str] = None
    ignored_reason: Optional[str] = None


class AstIndex(BaseModel):
    """Complete deterministic AST span catalog for a repository."""

    root: str
    files: List[str] = Field(default_factory=list)
    units: List[AstUnit] = Field(default_factory=list)

    def semantic_units(self) -> List[AstUnit]:
        """Returns all non-ignored AST units that must be accounted for in specs."""
        return [u for u in self.units if u.kind != "ignored"]

    def uncovered_units(self, covered_ids: Set[str]) -> List[AstUnit]:
        """Returns semantic AST units not yet linked to any How/What node."""
        return [u for u in self.semantic_units() if u.ast_id not in covered_ids]

    def coverage_ratio(self, covered_ids: Set[str]) -> float:
        """Returns fraction of semantic AST units covered (1.0 when empty)."""
        sem = self.semantic_units()
        return sum(1 for u in sem if u.ast_id in covered_ids) / len(sem) if sem else 1.0


def _html_tag_name(node: Node, src_bytes: bytes) -> Optional[str]:
    tag_n = next((c for c in node.children if c.type in ("start_tag", "self_closing_tag")), None)
    name_n = next((c for c in tag_n.children if c.type == "tag_name"), None) if tag_n else None
    return src_bytes[name_n.start_byte:name_n.end_byte].decode("utf-8", errors="replace").lower() if name_n else None


def _node_name(node: Node, src_bytes: bytes, rel_path: str) -> str:
    if node.type in ("module", "program", "document"):
        return Path(rel_path).stem
    if node.type == "element":
        return _html_tag_name(node, src_bytes) or "element"
    name_node = node.child_by_field_name("name") or node.child_by_field_name("function")
    if name_node is not None and name_node.type == "attribute":
        name_node = name_node.child_by_field_name("attribute") or name_node
    elif name_node is not None and name_node.type == "member_expression":
        name_node = name_node.child_by_field_name("property") or name_node
    elif name_node is None and node.type == "arrow_function" and node.parent and node.parent.type == "variable_declarator":
        name_node = node.parent.child_by_field_name("name")
    if name_node is not None:
        return src_bytes[name_node.start_byte:name_node.end_byte].decode("utf-8", errors="replace")
    return node.type


def _walk_node(
    node: Node,
    src_bytes: bytes,
    rel_path: str,
    lang: str,
    parent_id: Optional[str],
    include_ignored: bool,
    out: List[AstUnit],
) -> None:
    mapped = _KIND_MAP.get(node.type)
    if mapped is None and node.type == "element":
        tag = _html_tag_name(node, src_bytes)
        if tag in _HTML_UI_TAGS:
            mapped = ("ui_element", None)
    next_parent = parent_id
    if mapped is not None:
        kind, reason = mapped
        if kind != "ignored" or include_ignored:
            name = _node_name(node, src_bytes, rel_path)
            s_line, e_line = node.start_point[0] + 1, node.end_point[0] + 1
            ast_id = f"{rel_path}:{s_line}-{e_line}:{kind}:{name}"
            out.append(AstUnit(
                ast_id=ast_id, file=rel_path, language=lang, kind=kind, name=name,
                node_type=node.type, start_line=s_line, end_line=e_line,
                start_byte=node.start_byte, end_byte=node.end_byte,
                parent_id=parent_id, ignored_reason=reason,
            ))
            if kind in ("module", "class", "function"):
                next_parent = ast_id
    for child in node.children:
        _walk_node(child, src_bytes, rel_path, lang, next_parent, include_ignored, out)


def index_repository(repo_root: str | Path, include_ignored: bool = True) -> AstIndex:
    """Walks a repository and builds a deterministic tree-sitter AstIndex for Python and Java files."""
    root = Path(repo_root).resolve()
    files: List[str] = []
    units: List[AstUnit] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or any(part in _SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        lang = _EXT_TO_LANG.get(path.suffix.lower())
        if not lang:
            continue
        rel_path = path.relative_to(root).as_posix()
        src_bytes = path.read_bytes()
        tree = _PARSERS[lang].parse(src_bytes)
        files.append(rel_path)
        _walk_node(tree.root_node, src_bytes, rel_path, lang, None, include_ignored, units)
    return AstIndex(root=str(root), files=files, units=units)
