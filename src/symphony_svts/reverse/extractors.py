"""Language-neutral Code IR and Python/Java tree-sitter extractors."""

from pathlib import Path
import re
from typing import Dict, List, Optional, Set, Tuple
from pydantic import BaseModel, Field
from tree_sitter import Node

from symphony_svts.reverse.indexer import _PARSERS, AstIndex, AstUnit, index_repository

_PY_ROUTE_RE = re.compile(r"\.(get|post|put|patch|delete|route)\(\s*['\"]([^'\"]+)['\"]", re.I)
_JAVA_MAP_RE = re.compile(r"@(Get|Post|Put|Patch|Delete|Request)Mapping\((?:[^)]*(?:value|path)\s*=\s*)?['\"]([^'\"]+)['\"]")
_ROLE_RE = re.compile(r"(?:hasRole|require_role|RolesAllowed)\(\s*['\"]([^'\"]+)['\"]")
_STATUS_CODE_RE = re.compile(r"(?:status_code\s*=|(?:send_response|_send_json|_send_html)\(\s*)([45]\d{2})")
_STDLIB_PATH_RE = re.compile(r"(?:^|\b)(?:self\.)?path\s*(?:==\s*['\"]([^'\"]+)['\"]|\.startswith\(\s*['\"]([^'\"]+)['\"]\s*\))")
_JS_FETCH_RE = re.compile(r"fetch\(\s*[`'\"]([^`'\"]+)[`'\"]")
_HTML_LABEL_RE = re.compile(r"(?:id|name|aria-label)\s*=\s*['\"]([^'\"]+)['\"]")
_JAVA_STATUS_MAP: Dict[str, int] = {
    "BAD_REQUEST": 400, "UNAUTHORIZED": 401, "FORBIDDEN": 403, "NOT_FOUND": 404, "METHOD_NOT_ALLOWED": 405,
    "CONFLICT": 409, "PAYLOAD_TOO_LARGE": 413, "UNSUPPORTED_MEDIA_TYPE": 415, "UNPROCESSABLE_ENTITY": 422,
    "TOO_MANY_REQUESTS": 429, "INTERNAL_SERVER_ERROR": 500, "BAD_GATEWAY": 502, "SERVICE_UNAVAILABLE": 503, "GATEWAY_TIMEOUT": 504,
}


class ExtractedRoute(BaseModel):
    """Normalized HTTP endpoint extracted from Python or Java AST."""

    endpoint: str
    method: str
    handler_name: str
    file: str
    ast_id: str
    source_ref: str
    allowed_roles: List[str] = Field(default_factory=list)
    error_statuses: List[int] = Field(default_factory=list)
    covered_ast_ids: List[str] = Field(default_factory=list)


class ExtractedModule(BaseModel):
    """Normalized code module extracted for code_how verification."""

    module_name: str
    file: str
    ast_id: str
    source_ref: str
    classes: List[str] = Field(default_factory=list)
    calls: List[str] = Field(default_factory=list)
    imports: List[str] = Field(default_factory=list)
    covered_ast_ids: List[str] = Field(default_factory=list)


class ExtractedFunction(BaseModel):
    """Normalized function/method signature extracted from Python AST."""

    module_name: str
    name: str
    qualname: str
    params: List[str] = Field(default_factory=list)
    is_method: bool = False
    file: str
    ast_id: str
    source_ref: str


class ExtractedView(BaseModel):
    """Normalized frontend UI view extracted from HTML or JavaScript AST."""

    view_id: str
    file: str
    ast_id: str
    source_ref: str
    controls: List[str] = Field(default_factory=list)
    api_calls: List[str] = Field(default_factory=list)
    covered_ast_ids: List[str] = Field(default_factory=list)


class CodeIR(BaseModel):
    """Combined AST index and extracted route/module/view IR for a repository."""

    index: AstIndex
    routes: List[ExtractedRoute] = Field(default_factory=list)
    modules: List[ExtractedModule] = Field(default_factory=list)
    functions: List[ExtractedFunction] = Field(default_factory=list)
    views: List[ExtractedView] = Field(default_factory=list)

    def covered_ast_ids(self) -> Set[str]:
        """Returns all AST unit IDs accounted for by extracted routes, modules, and views."""
        return (
            {aid for r in self.routes for aid in r.covered_ast_ids}
            | {aid for m in self.modules for aid in m.covered_ast_ids}
            | {aid for v in self.views for aid in v.covered_ast_ids}
        )


def _text(node: Node, src: bytes) -> str:
    return src[node.start_byte:node.end_byte].decode("utf-8", errors="replace")


def _extract_statuses(body_text: str) -> List[int]:
    codes = {int(m) for m in _STATUS_CODE_RE.findall(body_text)}
    codes |= {code for name, code in _JAVA_STATUS_MAP.items() if name in body_text}
    return sorted(codes)


def _units_in_span(units: List[AstUnit], start_byte: int, end_byte: int) -> List[str]:
    return [u.ast_id for u in units if u.kind != "ignored" and u.start_byte >= start_byte and u.end_byte <= end_byte]


def _join_paths(prefix: str, suffix: str) -> str:
    if not prefix:
        return suffix if suffix.startswith("/") else f"/{suffix}"
    return f"/{prefix.strip('/')}/{suffix.strip('/')}".replace("//", "/")


def _extract_python_routes(root_node: Node, src: bytes, rel_path: str, file_units: List[AstUnit]) -> List[ExtractedRoute]:
    routes: List[ExtractedRoute] = []
    fn_map = {u.start_byte: u for u in file_units if u.kind == "function"}

    def walk(node: Node) -> None:
        if node.type == "decorated_definition":
            decs = [_text(c, src) for c in node.children if c.type == "decorator"]
            fn = next((c for c in node.children if c.type == "function_definition"), None)
            if fn is not None:
                dec_text = "\n".join(decs)
                m = _PY_ROUTE_RE.search(dec_text)
                if m:
                    method, endpoint = m.group(1).lower(), m.group(2)
                    if method == "route":
                        method = "get"
                    fn_unit = fn_map.get(fn.start_byte)
                    fn_text = _text(fn, src)
                    name_n = fn.child_by_field_name("name")
                    h_name = _text(name_n, src) if name_n else "handler"
                    s_line, e_line = fn.start_point[0] + 1, fn.end_point[0] + 1
                    routes.append(ExtractedRoute(
                        endpoint=endpoint, method=method, handler_name=h_name, file=rel_path,
                        ast_id=fn_unit.ast_id if fn_unit else f"{rel_path}:{s_line}-{e_line}:function:{h_name}",
                        source_ref=f"{rel_path}:{s_line}-{e_line}",
                        allowed_roles=sorted(set(_ROLE_RE.findall(dec_text + "\n" + fn_text))),
                        error_statuses=_extract_statuses(fn_text),
                        covered_ast_ids=_units_in_span(file_units, fn.start_byte, fn.end_byte),
                    ))
        elif node.type == "function_definition":
            name_n = node.child_by_field_name("name")
            fn_name = _text(name_n, src) if name_n else ""
            if fn_name in ("do_GET", "do_POST", "do_PUT", "do_PATCH", "do_DELETE"):
                verb = fn_name[3:].lower()
                fn_unit = fn_map.get(node.start_byte)
                seen_eps: Set[str] = set()
                for br in (u for u in file_units if u.kind == "branch" and u.start_byte >= node.start_byte and u.end_byte <= node.end_byte):
                    br_text = src[br.start_byte:br.end_byte].decode("utf-8", errors="replace")
                    pm = _STDLIB_PATH_RE.search(br_text.splitlines()[0])
                    if pm and (ep := pm.group(1) or pm.group(2)) not in seen_eps:
                        seen_eps.add(ep)
                        routes.append(ExtractedRoute(
                            endpoint=ep, method=verb, handler_name=fn_name, file=rel_path,
                            ast_id=br.ast_id, source_ref=f"{rel_path}:{br.start_line}-{br.end_line}",
                            allowed_roles=sorted(set(_ROLE_RE.findall(br_text))),
                            error_statuses=_extract_statuses(br_text),
                            covered_ast_ids=_units_in_span(file_units, br.start_byte, br.end_byte) + ([fn_unit.ast_id] if fn_unit else []),
                        ))
        for ch in node.children:
            walk(ch)

    walk(root_node)
    return routes


def _extract_java_routes(root_node: Node, src: bytes, rel_path: str, file_units: List[AstUnit]) -> List[ExtractedRoute]:
    routes: List[ExtractedRoute] = []
    fn_map = {u.start_byte: u for u in file_units if u.kind == "function"}

    def walk(node: Node, class_prefix: str = "") -> None:
        next_prefix = class_prefix
        if node.type == "class_declaration":
            mods = next((c for c in node.children if c.type == "modifiers"), None)
            if mods is not None:
                pm = _JAVA_MAP_RE.search(_text(mods, src))
                if pm:
                    next_prefix = pm.group(2)
        elif node.type == "method_declaration":
            mods = next((c for c in node.children if c.type == "modifiers"), None)
            mod_text = _text(mods, src) if mods is not None else ""
            mm = _JAVA_MAP_RE.search(mod_text)
            if mm:
                rm = re.search(r"RequestMethod\.(GET|POST|PUT|PATCH|DELETE)", mod_text)
                verb = (rm.group(1) if rm and mm.group(1).lower() == "request" else ("get" if mm.group(1).lower() == "request" else mm.group(1))).lower()
                endpoint = _join_paths(class_prefix, mm.group(2))
                fn_unit = fn_map.get(node.start_byte)
                fn_text = _text(node, src)
                name_n = node.child_by_field_name("name")
                h_name = _text(name_n, src) if name_n else "handler"
                s_line, e_line = node.start_point[0] + 1, node.end_point[0] + 1
                routes.append(ExtractedRoute(
                    endpoint=endpoint, method=verb, handler_name=h_name, file=rel_path,
                    ast_id=fn_unit.ast_id if fn_unit else f"{rel_path}:{s_line}-{e_line}:function:{h_name}",
                    source_ref=f"{rel_path}:{s_line}-{e_line}",
                    allowed_roles=sorted(set(_ROLE_RE.findall(mod_text + "\n" + fn_text))),
                    error_statuses=_extract_statuses(fn_text),
                    covered_ast_ids=_units_in_span(file_units, node.start_byte, node.end_byte),
                ))
        for ch in node.children:
            walk(ch, next_prefix)

    walk(root_node)
    return routes


def _param_names(pn: Optional[Node], src: bytes) -> List[str]:
    if pn is None:
        return []
    out: List[str] = []
    for ch in pn.children:
        if ch.type == "identifier":
            out.append(_text(ch, src))
        elif ch.type in ("typed_parameter", "default_parameter", "typed_default_parameter", "list_splat_pattern", "dictionary_splat_pattern", "formal_parameter", "spread_parameter"):
            id_n = ch.child_by_field_name("name") or next((c for c in ch.children if c.type == "identifier"), None)
            if id_n is not None:
                out.append(_text(id_n, src))
    return out


def _extract_python_functions(root_node: Node, src: bytes, rel_path: str, mod_name: str, file_units: List[AstUnit]) -> List[ExtractedFunction]:
    fns: List[ExtractedFunction] = []
    fn_map = {u.start_byte: u for u in file_units if u.kind == "function"}

    def walk(node: Node, cls_name: Optional[str] = None) -> None:
        if node.type in ("class_definition", "class_declaration"):
            cn = node.child_by_field_name("name")
            cname = _text(cn, src) if cn else cls_name
            for ch in node.children:
                walk(ch, cname)
            return
        if node.type in ("function_definition", "method_declaration"):
            nn = node.child_by_field_name("name")
            fname = _text(nn, src) if nn else ""
            if fname and not fname.startswith("__"):
                params = _param_names(node.child_by_field_name("parameters"), src)
                u = fn_map.get(node.start_byte)
                s_l, e_l = node.start_point[0] + 1, node.end_point[0] + 1
                fns.append(ExtractedFunction(
                    module_name=mod_name, name=fname, qualname=f"{cls_name}.{fname}" if cls_name else fname,
                    params=params, is_method=cls_name is not None, file=rel_path,
                    ast_id=u.ast_id if u else f"{rel_path}:{s_l}-{e_l}:function:{fname}", source_ref=f"{rel_path}:{s_l}-{e_l}",
                ))
            return
        for ch in node.children:
            walk(ch, cls_name)

    walk(root_node)
    return fns


_IMPORT_RE = re.compile(r"^\s*(?:from\s+([\w.]+)\s+import\s+([\w.,\s*]+)|import\s+([\w.,\s]+))")


def _extract_imports(root_node: Node, src: bytes, lang: str) -> List[str]:
    imps: Set[str] = set()
    for ch in root_node.children:
        if ch.type in ("import_statement", "import_from_statement", "import_declaration"):
            txt = _text(ch, src).rstrip(";")
            if lang == "java":
                imps.add(txt.replace("import", "").replace("static", "").strip())
            elif (m := _IMPORT_RE.match(txt)):
                if m.group(1):
                    base = m.group(1).strip()
                    imps.add(base)
                    imps.update(f"{base}.{p.strip().split()[0]}" for p in m.group(2).split(",") if p.strip() and p.strip() != "*")
                elif m.group(3):
                    imps.update(p.strip().split()[0] for p in m.group(3).split(",") if p.strip())
    return sorted(imps)


def extract_code_ir(repo_root: str | Path) -> CodeIR:
    """Indexes a Python/Java repository and extracts normalized routes, roles, errors, and modules."""
    idx = index_repository(repo_root)
    root = Path(idx.root)
    by_file: Dict[str, List[AstUnit]] = {}
    for u in idx.units:
        by_file.setdefault(u.file, []).append(u)

    routes: List[ExtractedRoute] = []
    modules: List[ExtractedModule] = []
    functions: List[ExtractedFunction] = []
    views: List[ExtractedView] = []
    for rel_path in idx.files:
        f_units = by_file.get(rel_path, [])
        src = (root / rel_path).read_bytes()
        ext = Path(rel_path).suffix.lower()
        lang = {".py": "python", ".java": "java", ".html": "html"}.get(ext, "javascript")
        tree = _PARSERS[lang].parse(src)
        mod_unit = next((u for u in f_units if u.kind == "module"), None)
        mod_name = rel_path.rsplit(".", 1)[0].replace("/", ".")
        if lang in ("html", "javascript"):
            src_text = src.decode("utf-8", errors="replace")
            controls = sorted({m for u in f_units if u.kind == "ui_element" for m in _HTML_LABEL_RE.findall(src[u.start_byte:u.end_byte].decode("utf-8", errors="replace"))})
            views.append(ExtractedView(
                view_id=mod_name, file=rel_path,
                ast_id=mod_unit.ast_id if mod_unit else f"{rel_path}:1-1:module:{mod_name}",
                source_ref=f"{rel_path}:1-{mod_unit.end_line if mod_unit else 1}",
                controls=controls,
                api_calls=sorted(set(_JS_FETCH_RE.findall(src_text))),
                covered_ast_ids=[u.ast_id for u in f_units if u.kind != "ignored"],
            ))
            continue
        routes.extend(
            _extract_python_routes(tree.root_node, src, rel_path, f_units)
            if lang == "python"
            else _extract_java_routes(tree.root_node, src, rel_path, f_units)
        )
        if lang in ("python", "java"):
            functions.extend(_extract_python_functions(tree.root_node, src, rel_path, mod_name, f_units))
        modules.append(ExtractedModule(
            module_name=mod_name, file=rel_path,
            ast_id=mod_unit.ast_id if mod_unit else f"{rel_path}:1-1:module:{mod_name}",
            source_ref=f"{rel_path}:1-{mod_unit.end_line if mod_unit else 1}",
            classes=sorted({u.name for u in f_units if u.kind == "class"}),
            calls=sorted({u.name for u in f_units if u.kind == "call" and u.name.isidentifier()}),
            imports=_extract_imports(tree.root_node, src, lang),
            covered_ast_ids=[u.ast_id for u in f_units if u.kind != "ignored"],
        ))
    return CodeIR(index=idx, routes=routes, modules=modules, functions=functions, views=views)
