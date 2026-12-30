"""Dependency-ordered fixtures, opt-in runtime loaders, and local HTTP stub server."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.metadata import entry_points
import inspect
import json
import threading
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlsplit

import networkx as nx

ALLOWED_RUNTIME_GROUPS = frozenset({"symphony_svts.context", "symphony_svts.fixtures"})


@dataclass(frozen=True)
class _FixtureSpec:
    name: str
    setup: Callable[[], Any]
    teardown: Optional[Callable[..., Any]]
    depends_on: Tuple[str, ...]


class FixtureManager:
    """Runs fixture setup in topological dependency order and tears down in LIFO order."""

    def __init__(self) -> None:
        self._registry: Dict[str, _FixtureSpec] = {}

    def register(self, name: str, setup: Callable[[], Any], teardown: Optional[Callable[..., Any]] = None, depends_on: Iterable[str] = ()) -> None:
        self._registry[name] = _FixtureSpec(name, setup, teardown, tuple(dict.fromkeys(depends_on)))

    def _order(self, names: Iterable[str]) -> List[_FixtureSpec]:
        graph = nx.DiGraph()
        pending = list(dict.fromkeys(names))
        seen = set()
        while pending:
            current = pending.pop()
            if current in seen:
                continue
            if current not in self._registry:
                raise KeyError(f"Unknown fixture {current!r}")
            seen.add(current)
            graph.add_node(current)
            for dep in self._registry[current].depends_on:
                if dep not in self._registry:
                    raise KeyError(f"Fixture {current!r} depends on unknown fixture {dep!r}")
                graph.add_edge(dep, current)
                pending.append(dep)
        try:
            ordered = list(nx.lexicographical_topological_sort(graph))
        except nx.NetworkXUnfeasible as exc:
            raise ValueError("Cyclic fixture dependency detected") from exc
        return [self._registry[n] for n in ordered]

    @contextmanager
    def scope(self, names: Iterable[str]) -> Iterator[Dict[str, Any]]:
        specs = self._order(names)
        values: Dict[str, Any] = {}
        teardowns: List[Tuple[Callable[..., Any], Any]] = []
        body_failed = False
        try:
            for spec in specs:
                val = spec.setup()
                values[spec.name] = val
                if spec.teardown is not None:
                    teardowns.append((spec.teardown, val))
            yield values
        except BaseException:
            body_failed = True
            raise
        finally:
            first_err: Optional[BaseException] = None
            while teardowns:
                fn, val = teardowns.pop()
                try:
                    sig = inspect.signature(fn)
                    positional = [p for p in sig.parameters.values() if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
                    fn(val) if positional else fn()
                except BaseException as exc:
                    if first_err is None:
                        first_err = exc
            if first_err is not None and not body_failed:
                raise first_err


def load_runtime_group(group: str, names: Iterable[str]) -> List[Any]:
    """Opt-in entry-point loader for ``symphony_svts.context`` / ``symphony_svts.fixtures``."""
    if group not in ALLOWED_RUNTIME_GROUPS:
        raise ValueError(f"Disallowed runtime group {group!r}; expected one of {sorted(ALLOWED_RUNTIME_GROUPS)}")
    requested = list(dict.fromkeys(names))
    if not requested:
        return []
    try:
        available = {ep.name: ep for ep in entry_points(group=group)}
    except Exception:
        return []
    loaded: List[Any] = []
    for name in requested:
        ep = available.get(name)
        if ep is None:
            continue
        try:
            loaded.append(ep.load())
        except Exception:
            continue
    return loaded


class LocalStubServer:
    """Lightweight stdlib ``http.server`` stub with route registration and call assertions."""

    def __init__(self, host: str = "127.0.0.1", port: int = 0) -> None:
        self.host = host
        self.port = port
        self._lock = threading.Lock()
        self._routes: Dict[Tuple[str, str], Tuple[int, bytes, Dict[str, str]]] = {}
        self._calls: List[Dict[str, Any]] = []
        self._server: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    def set_route(self, method: str, path: str, status: int = 200, body: Any = "", headers: Optional[Dict[str, str]] = None) -> None:
        hdrs = dict(headers or {})
        if isinstance(body, (dict, list)):
            payload = json.dumps(body).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/json")
        elif isinstance(body, bytes):
            payload = body
        else:
            payload = str(body).encode("utf-8")
            hdrs.setdefault("Content-Type", "text/plain; charset=utf-8")
        with self._lock:
            self._routes[(method.upper(), path)] = (int(status), payload, hdrs)

    def clear_calls(self) -> None:
        with self._lock:
            self._calls.clear()

    @property
    def base_url(self) -> str:
        if self._server is None:
            raise RuntimeError("LocalStubServer has not been started")
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}"

    def start(self) -> str:
        if self._server is not None:
            return self.base_url
        outer = self

        class _Handler(BaseHTTPRequestHandler):
            def _dispatch(self) -> None:
                parsed = urlsplit(self.path)
                length = int(self.headers.get("Content-Length") or 0)
                raw_body = self.rfile.read(length) if length else b""
                method = self.command.upper()
                with outer._lock:
                    outer._calls.append({"method": method, "path": parsed.path, "query": parsed.query, "body": raw_body})
                    entry = outer._routes.get((method, parsed.path))
                if entry is None:
                    data = json.dumps({"error": "unmatched route", "method": method, "path": parsed.path}).encode("utf-8")
                    self.send_response(404)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                status, data, hdrs = entry
                self.send_response(status)
                for key, val in hdrs.items():
                    self.send_header(key, val)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = _dispatch

            def log_message(self, format: str, *args: Any) -> None:
                return

        self._server = ThreadingHTTPServer((self.host, self.port), _Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self.base_url

    def stop(self) -> None:
        if self._server is None:
            return
        self._server.shutdown()
        self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5.0)
        self._server = None
        self._thread = None

    def assert_outbound(self, method: str, path: str, min_calls: int = 1) -> List[Dict[str, Any]]:
        target = (method.upper(), path)
        with self._lock:
            matches = [c for c in self._calls if (c["method"], c["path"]) == target]
            seen = [(c["method"], c["path"]) for c in self._calls]
        if len(matches) < min_calls:
            raise AssertionError(f"Expected >= {min_calls} outbound {target[0]} {target[1]} call(s), saw {len(matches)} (recorded: {seen})")
        return matches

    def __enter__(self) -> LocalStubServer:
        self.start()
        return self

    def __exit__(self, *_: Any) -> None:
        self.stop()


__all__ = ["ALLOWED_RUNTIME_GROUPS", "FixtureManager", "LocalStubServer", "load_runtime_group"]
