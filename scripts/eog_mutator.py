#!/usr/bin/env python3
"""App-agnostic EoG Phase 2: Weak-Oracle Hunter via HTTP/JSON Response Mutation.

Starts the target app on an internal port, fronts it with a stdlib HTTP proxy
that injects generic JSON response mutations (zero_numbers, flip_booleans,
corrupt_status_strings), identifies escaped mutants (tests still pass), and
prompts local Ollama (qwen4:35b-a3b-q4_K_M) to propose stronger assert_payload
oracles in what_eog_hardened.yaml — verified both against the live unmutated
app (must pass) and against the escaped mutants (must catch).
"""

from __future__ import annotations

import argparse
import http.client
import http.server
import json
import os
import shutil
import socketserver
import subprocess
import sys
import tempfile
import threading
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from eog_proposer import (  # noqa: E402
    DEFAULT_MODEL,
    DEFAULT_OLLAMA_URL,
    _NO_PROXY_OPENER,
    _call_ollama,
    _load_yaml_files,
    _run,
    _sanitize_proposal,
    _summarize_spec,
    _wait_for_server,
)


def _mutate_json(obj: Any, mode: str) -> Any:
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if mode == "corrupt_status_strings" and k in ("status", "state", "decision") and isinstance(v, str):
                out[k] = "CORRUPTED_BY_MUTANT"
            else:
                out[k] = _mutate_json(v, mode)
        return out
    if isinstance(obj, list):
        return [_mutate_json(x, mode) for x in obj]
    if mode == "flip_booleans" and isinstance(obj, bool):
        return not obj
    if mode == "zero_numbers" and isinstance(obj, (int, float)) and not isinstance(obj, bool):
        return 0
    return obj


class _MutatingProxyServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


def _start_proxy(
    proxy_port: int,
    target_port: int,
    mode: Optional[str],
    captured: List[Dict[str, Any]],
    target_path: Optional[str] = None,
) -> _MutatingProxyServer:
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _forward(self) -> None:
            length = int(self.headers.get("Content-Length", 0) or 0)
            body = self.rfile.read(length) if length > 0 else None
            headers = {k: v for k, v in self.headers.items() if k.lower() not in ("host", "accept-encoding", "connection")}
            conn = http.client.HTTPConnection("127.0.0.1", target_port, timeout=10)
            try:
                conn.request(self.command, self.path, body=body, headers=headers)
                resp = conn.getresponse()
                status = resp.status
                resp_headers = resp.getheaders()
                try:
                    resp_body = resp.read()
                except ConnectionResetError:
                    resp_body = b""
            finally:
                conn.close()

            ctype = next((v for k, v in resp_headers if k.lower() == "content-type"), "")
            req_path = self.path.split("?", 1)[0]
            if 200 <= status < 300 and "application/json" in ctype.lower() and req_path not in ("/reset", "/login"):
                try:
                    parsed = json.loads(resp_body.decode("utf-8"))
                    if mode and (target_path is None or req_path == target_path):
                        mutated = _mutate_json(parsed, mode)
                        if mutated != parsed and len(captured) < 15:
                            captured.append({"method": self.command, "path": req_path, "original": parsed, "mutated": mutated})
                        resp_body = json.dumps(mutated).encode("utf-8")
                    elif mode is None and len(captured) < 50:
                        captured.append({"method": self.command, "path": req_path, "original": parsed})
                except Exception:
                    pass

            self.send_response(status)
            for k, v in resp_headers:
                if k.lower() not in ("content-length", "transfer-encoding", "connection"):
                    self.send_header(k, v)
            self.send_header("Content-Length", str(len(resp_body)))
            self.end_headers()
            self.wfile.write(resp_body)

        def do_GET(self) -> None: self._forward()
        def do_POST(self) -> None: self._forward()
        def do_PUT(self) -> None: self._forward()
        def do_PATCH(self) -> None: self._forward()
        def do_DELETE(self) -> None: self._forward()

    srv = _MutatingProxyServer(("127.0.0.1", proxy_port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def _run_pytest_against(test_dir: Path, base_url: str, python_exe: str) -> subprocess.CompletedProcess[str]:
    clean_env = {k: v for k, v in os.environ.items() if k.lower() not in ("http_proxy", "https_proxy", "all_proxy")}
    clean_env["NO_PROXY"] = "127.0.0.1,localhost"
    return subprocess.run(
        [python_exe, "-m", "pytest", str(test_dir), "--base-url", base_url, "-q"],
        text=True,
        capture_output=True,
        check=False,
        env=clean_env,
    )


def _generate_tests(spec_dir: Path, extra_spec: Optional[Dict[str, Any]], python_exe: str, tmp_root: Path) -> Tuple[Path, Path]:
    tmp_spec = tmp_root / "spec"
    tmp_gen = tmp_root / "generated"
    if tmp_spec.exists():
        shutil.rmtree(tmp_spec)
    if tmp_gen.exists():
        shutil.rmtree(tmp_gen)
    shutil.copytree(spec_dir, tmp_spec)
    if extra_spec:
        (tmp_spec / "what_eog_hardened.yaml").write_text(yaml.safe_dump(extra_spec, sort_keys=False), encoding="utf-8")
    _run([python_exe, "-m", "symphony_svts.tooling.cli", "lint", str(tmp_spec)])
    _run([python_exe, "-m", "symphony_svts.tooling.cli", "generate", str(tmp_spec), "--out", str(tmp_gen)])
    return tmp_spec, tmp_gen


def main() -> int:
    parser = argparse.ArgumentParser(description="App-agnostic EoG Phase 2 Weak-Oracle Hunter.")
    parser.add_argument("--spec-dir", required=True)
    parser.add_argument("--server-cmd", required=True, help="Python -c snippet launching app on --app-port")
    parser.add_argument("--app-port", type=int, default=8010)
    parser.add_argument("--proxy-port", type=int, default=8000)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--ollama-url", default=DEFAULT_OLLAMA_URL)
    parser.add_argument("--max-proposals", type=int, default=4)
    parser.add_argument("--max-endpoints", type=int, default=8)
    parser.add_argument("--out-yaml", default=None)
    args = parser.parse_args()

    spec_dir = Path(args.spec_dir).resolve()
    python_exe = sys.executable
    app_base = f"http://127.0.0.1:{args.app_port}"
    proxy_base = f"http://127.0.0.1:{args.proxy_port}"
    mutants = ["zero_numbers", "flip_booleans", "corrupt_status_strings"]

    app_proc = subprocess.Popen([python_exe, "-c", args.server_cmd], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        _wait_for_server(app_base)
        with tempfile.TemporaryDirectory(prefix="eog_mutate_") as tmp:
            tmp_root = Path(tmp)
            _, gen_dir = _generate_tests(spec_dir, None, python_exe, tmp_root)

            # 1. Baseline unmutated check
            base_capture: List[Dict[str, Any]] = []
            proxy = _start_proxy(args.proxy_port, args.app_port, None, base_capture)
            base_run = _run_pytest_against(gen_dir, proxy_base, python_exe)
            proxy.shutdown()
            proxy.server_close()
            if base_run.returncode != 0:
                print(json.dumps({"status": "baseline_failed", "output": base_run.stdout[-1500:]}, indent=2))
                return 1

            # 2. Run mutants per discovered JSON endpoint (true weak-oracle frontier)
            endpoints = sorted({c["path"] for c in base_capture})[: args.max_endpoints]
            escaped: List[Dict[str, Any]] = []
            caught: List[Dict[str, str]] = []
            for ep in endpoints:
                for mode in mutants:
                    cap: List[Dict[str, Any]] = []
                    p = _start_proxy(args.proxy_port, args.app_port, mode, cap, target_path=ep)
                    res = _run_pytest_against(gen_dir, proxy_base, python_exe)
                    p.shutdown()
                    p.server_close()
                    if not cap:
                        continue  # this mutant type didn't apply to this endpoint's JSON shape
                    if res.returncode == 0:
                        escaped.append({"path": ep, "mutant": mode, "sample_payloads": cap[:2]})
                    else:
                        caught.append({"path": ep, "mutant": mode})

            if not escaped:
                print(json.dumps({"status": "no_weak_oracles_found", "endpoints_tested": endpoints, "caught_mutants": caught}, indent=2))
                return 0

            # 3. Ask Ollama to strengthen weak oracles based on escaped mutants
            summary, how_ids, existing_what_ids, plugins = _summarize_spec(spec_dir)
            prompt = (
                f"These JSON response mutants ESCAPED the current test suite (all tests still passed!):\n"
                f"{json.dumps(escaped, indent=2)}\n\n"
                f"Propose up to {args.max_proposals} NEW `Rule_Eog_Oracle_*` nodes & bindings that strengthen `assert_payload` "
                "on the affected `how_targets` so these corrupted payloads are caught.\n"
                "Rules: use exact `how_targets` from `how_nodes`, `policy: any_how`, `channel: api`, `invariant.expect_status: 200`, "
                "and `invariant.assert_payload` matching the unmutated `original` fields.\n"
                'Return JSON: {"nodes": [{"id": "...", "type": "Rule"}], "bindings": [...]}\n\n'
                f"how_nodes: {json.dumps(summary['how_nodes'])}"
            )
            raw = _call_ollama(args.ollama_url, args.model, [
                {"role": "system", "content": "Respond ONLY with valid JSON. No markdown fences."},
                {"role": "user", "content": prompt},
            ])
            hardened = _sanitize_proposal(raw, how_ids, existing_what_ids, f"{spec_dir.name}EogHardened", plugins)

            # 4. Keep only hardened bindings that pass unmutated AND catch >=1 escaped mutant
            accepted: List[Dict[str, Any]] = []
            node_map = {n["id"]: n for n in hardened.get("nodes") or []}
            for b in hardened.get("bindings") or []:
                sub = {
                    **{k: v for k, v in hardened.items() if k not in ("nodes", "bindings")},
                    "nodes": [node_map.get(b["what_id"], {"id": b["what_id"], "type": "Rule"})],
                    "bindings": [b],
                }
                try:
                    _, sub_gen = _generate_tests(spec_dir, sub, python_exe, tmp_root)
                except subprocess.CalledProcessError:
                    continue
                p_ok = _start_proxy(args.proxy_port, args.app_port, None, [])
                r_ok = _run_pytest_against(sub_gen, proxy_base, python_exe)
                p_ok.shutdown()
                p_ok.server_close()
                if r_ok.returncode != 0:
                    continue

                newly_caught = []
                for e in escaped:
                    pm = _start_proxy(args.proxy_port, args.app_port, e["mutant"], [], target_path=e["path"])
                    rm = _run_pytest_against(sub_gen, proxy_base, python_exe)
                    pm.shutdown()
                    pm.server_close()
                    if rm.returncode != 0:
                        newly_caught.append(f"{e['path']}:{e['mutant']}")
                if newly_caught:
                    accepted.append(b)

            final_spec = {
                **{k: v for k, v in hardened.items() if k not in ("nodes", "bindings")},
                "nodes": [node_map.get(b["what_id"], {"id": b["what_id"], "type": "Rule"}) for b in accepted],
                "bindings": accepted,
            }
            out_path = Path(args.out_yaml) if args.out_yaml else Path("build/eog_proposals") / spec_dir.name / "what_eog_hardened.yaml"
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(yaml.safe_dump(final_spec, sort_keys=False), encoding="utf-8")

            print(json.dumps({
                "status": "hardened" if accepted else "no_effective_hardening",
                "endpoints_tested": endpoints,
                "caught_before": caught,
                "escaped_before": [{"path": e["path"], "mutant": e["mutant"]} for e in escaped],
                "accepted_oracle_bindings": len(accepted),
                "hardened_path": str(out_path),
            }, indent=2))
            return 0
    finally:
        app_proc.terminate()
        app_proc.wait(timeout=5)


if __name__ == "__main__":
    raise SystemExit(main())
