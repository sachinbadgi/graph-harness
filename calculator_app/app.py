"""Scientific Calculator HTTP + React static server for SYMPHONY-SVTS."""

import ast
import json
import math
import mimetypes
import operator
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


_DIST_DIR = Path(__file__).resolve().parent.parent / "calculator_react" / "dist"

_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
}

_UNARY_OPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

_FUNCS = {
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "sqrt": math.sqrt,
    "log": math.log10,
    "ln": math.log,
    "pow": math.pow,
}

_CONSTS = {
    "pi": math.pi,
    "e": math.e,
}


def _eval_node(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.Name) and node.id in _CONSTS:
        return _CONSTS[node.id]
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        return _UNARY_OPS[type(node.op)](_eval_node(node.operand))
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        left = _eval_node(node.left)
        right = _eval_node(node.right)
        if isinstance(node.op, ast.Div) and right == 0:
            raise ZeroDivisionError("division_by_zero")
        return _BIN_OPS[type(node.op)](left, right)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS:
        args = [_eval_node(a) for a in node.args]
        return float(_FUNCS[node.func.id](*args))
    raise SyntaxError("invalid_expression")


def safe_eval(expression: str) -> Tuple[int, Dict[str, Any]]:
    try:
        tree = ast.parse(expression, mode="eval")
        val = _eval_node(tree)
        out: Any = int(val) if val.is_integer() else val
        return 200, {"result": out}
    except ZeroDivisionError:
        return 400, {"error": "division_by_zero"}
    except ValueError:
        return 400, {"error": "domain_error"}
    except SyntaxError:
        return 400, {"error": "invalid_expression"}


class CalcState:
    def __init__(self) -> None:
        self.history: List[Dict[str, Any]] = []
        self.last_result: Optional[Any] = None

    def reset(self) -> None:
        self.history.clear()
        self.last_result = None


def make_handler(state: CalcState):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send_json(self, status: int, payload: Dict[str, Any]) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_static(self, rel_path: str) -> None:
            target = (_DIST_DIR / rel_path.lstrip("/")).resolve()
            if not str(target).startswith(str(_DIST_DIR.resolve())) or not target.is_file():
                self._send_json(404, {"error": "not_found"})
                return
            mime, _ = mimetypes.guess_type(str(target))
            body = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", mime or "application/octet-stream")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            if self.path == "/":
                self._send_static("index.html")
                return
            if self.path.startswith("/assets/"):
                self._send_static(self.path)
                return
            if self.path == "/api/history":
                payload: Dict[str, Any] = {
                    "count": len(state.history),
                    "items": list(state.history),
                }
                if state.last_result is not None:
                    payload["result"] = state.last_result
                self._send_json(200, payload)
                return
            self._send_json(404, {"error": "not_found"})

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b""
            if self.path == "/reset":
                state.reset()
                self._send_json(200, {"status": "reset"})
                return
            if self.path == "/api/eval":
                data = json.loads(raw.decode("utf-8") or "{}")
                expr = str(data.get("expression", ""))
                status, payload = safe_eval(expr)
                if status == 200:
                    state.last_result = payload["result"]
                    state.history.append({"expression": expr, "result": payload["result"]})
                self._send_json(status, payload)
                return
            self._send_json(404, {"error": "not_found"})

    return Handler


def create_app_server(port: int = 8000) -> Tuple[ThreadingHTTPServer, int]:
    state = CalcState()
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(state))
    actual_port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, actual_port


if __name__ == "__main__":
    srv, bound_port = create_app_server(8000)
    print(f"Scientific Calculator running on http://127.0.0.1:{bound_port}")
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        srv.shutdown()
