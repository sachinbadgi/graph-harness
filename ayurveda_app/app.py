"""Zero-dependency HTTP service for the Ayurveda Knowledge Graph Domain Layer."""
from __future__ import annotations

import argparse
from concurrent.futures import Future
from dataclasses import asdict
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
import queue
import secrets
import threading
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse

from symphony_svts.ayurveda import (
    AyurvedaInvariantComposer,
    AyurvedaKnowledgeGraph,
    ChikitsaAdvisory,
    ChikitsaReasoner,
    ClinicalCase,
    ConvergenceGateResult,
    DravyaProfile,
    DravyagunaEvaluator,
    DravyagunaScore,
    ParsedToken,
    SanskritPipeline,
    StagedTriple,
)

_ROOT = Path(__file__).resolve().parent.parent
_REACT_DIST = _ROOT / "ayurveda_react" / "dist"

_DEMO_USERS: Dict[str, Tuple[str, str]] = {
    "practitioner": ("practitioner123", "Practitioner"),
    "scholar": ("scholar123", "Scholar"),
    "curator": ("curator123", "Curator"),
}

_CANONICAL_ROLES: Dict[str, str] = {
    "practitioner": "Practitioner",
    "scholar": "Scholar",
    "curator": "Curator",
}


class _KGActor:
    """Single-thread actor owning AyurvedaKnowledgeGraph for SQLite thread-safety."""

    def __init__(self, db_path: str = ":memory:") -> None:
        self._lock = threading.Lock()
        self._closed = False
        self._queue: queue.Queue[
            Optional[Tuple[Callable[[AyurvedaKnowledgeGraph], Any], Future[Any]]]
        ] = queue.Queue()
        self._ready: Future[None] = Future()
        self._thread = threading.Thread(
            target=self._run, args=(db_path,), daemon=True
        )
        self._thread.start()
        self._ready.result()

    def _run(self, db_path: str) -> None:
        try:
            kg = AyurvedaKnowledgeGraph(db_path=db_path)
            kg.bootstrap_seed()
            self._ready.set_result(None)
        except Exception as exc:
            self._ready.set_exception(exc)
            return

        try:
            while True:
                item = self._queue.get()
                if item is None:
                    break
                fn, fut = item
                try:
                    fut.set_result(fn(kg))
                except Exception as exc:
                    fut.set_exception(exc)
        finally:
            kg.close()

    def call(self, fn: Callable[[AyurvedaKnowledgeGraph], Any]) -> Any:
        """Execute a callable on the KG thread and return its result."""
        fut: Future[Any] = Future()
        with self._lock:
            if self._closed:
                raise RuntimeError("KnowledgeGraph actor is closed")
            self._queue.put((fn, fut))
        return fut.result()

    def close(self) -> None:
        """Shut down the KG actor thread and close SQLite."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._queue.put(None)
        self._thread.join(timeout=2.0)


class _AuthStore:
    """In-memory cookie session store with role-based demo credentials."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sessions: Dict[str, Dict[str, str]] = {}

    def login(self, username: str, password: str) -> Optional[Tuple[str, Dict[str, str]]]:
        """Validate demo credentials and issue a session token."""
        uname = username.strip().lower()
        entry = _DEMO_USERS.get(uname)
        if not entry or entry[0] != password:
            return None
        user = {"username": uname, "role": entry[1]}
        token = secrets.token_urlsafe(24)
        with self._lock:
            self._sessions[token] = user
        return token, user

    def logout(self, token: Optional[str]) -> None:
        """Invalidate an active session token if present."""
        if not token:
            return
        with self._lock:
            self._sessions.pop(token, None)

    @staticmethod
    def _parse_cookies(headers: Any) -> SimpleCookie:
        """Parse the Cookie header once per request."""
        jar = SimpleCookie()
        cookie_hdr = headers.get("Cookie", "")
        if cookie_hdr:
            try:
                jar.load(cookie_hdr)
            except Exception:
                return SimpleCookie()
        return jar

    def session_token_from_headers(
        self, headers: Any, cookies: Optional[SimpleCookie] = None
    ) -> Optional[str]:
        """Extract the svts_session cookie token if present."""
        jar = cookies if cookies is not None else self._parse_cookies(headers)
        if "svts_session" in jar and jar["svts_session"].value.strip():
            return jar["svts_session"].value.strip()
        return None

    def resolve_user(self, headers: Any) -> Optional[Dict[str, str]]:
        """Resolve the authenticated user from session cookie, role cookie, or X-Role."""
        jar = self._parse_cookies(headers)
        token = self.session_token_from_headers(headers, cookies=jar)
        if token:
            with self._lock:
                user = self._sessions.get(token)
            if user:
                return dict(user)

        if "svts_role" in jar and jar["svts_role"].value.strip():
            canon = _CANONICAL_ROLES.get(jar["svts_role"].value.strip().lower())
            if canon:
                return {"username": canon.lower(), "role": canon}

        x_role = headers.get("X-Role", "").strip().lower()
        if x_role in _CANONICAL_ROLES:
            canon = _CANONICAL_ROLES[x_role]
            return {"username": canon.lower(), "role": canon}

        return None


def _as_tuple(value: Any) -> Tuple[str, ...]:
    """Normalize a list, tuple, or comma-separated string into a tuple of strings."""
    if isinstance(value, (list, tuple)):
        return tuple(str(x).strip() for x in value if str(x).strip())
    if isinstance(value, str) and value.strip():
        return tuple(part.strip() for part in value.split(",") if part.strip())
    return ()


def _dravya_profile_from_dict(data: Dict[str, Any]) -> DravyaProfile:
    """Build a DravyaProfile from a KG entity or JSON payload dict."""
    raw_karma = data.get("dosha_karma")
    dosha_karma: Optional[Dict[str, int]] = None
    if isinstance(raw_karma, dict):
        try:
            dosha_karma = {str(k): int(v) for k, v in raw_karma.items()}
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid dosha_karma value: {exc}") from exc
    return DravyaProfile(
        id=str(data.get("id", data.get("name", "dravya:custom"))).strip(),
        name=str(data.get("name", data.get("id", "Custom Dravya"))).strip(),
        rasas=_as_tuple(data.get("rasas", data.get("rasa"))),
        gunas=_as_tuple(data.get("gunas", data.get("guna"))),
        virya=str(data.get("virya", "")).strip(),
        vipaka=str(data.get("vipaka", "")).strip(),
        dosha_karma=dosha_karma,
        phytochemicals=_as_tuple(data.get("phytochemicals")),
        protein_targets=_as_tuple(data.get("protein_targets")),
        mesh_ids=_as_tuple(data.get("mesh_ids")),
        doid_ids=_as_tuple(data.get("doid_ids")),
    )


def _serialize_dravyaguna_score(score: DravyagunaScore) -> Dict[str, Any]:
    """Serialize DravyagunaScore into a JSON-compatible dict."""
    return {
        "dravya_id": score.dravya_id,
        "name": score.name,
        "net_scores": dict(score.net_scores),
        "net_effect": {k: v.value for k, v in score.net_effect.items()},
        "tridosha_balancing": score.tridosha_balancing,
        "thermal_potency": score.thermal_potency,
        "post_digestive_effect": score.post_digestive_effect,
        "phytochemical_count": score.phytochemical_count,
        "target_count": score.target_count,
    }


def _evaluate_entity_rgvv(
    kg: AyurvedaKnowledgeGraph,
    evaluator: DravyagunaEvaluator,
    entity: Dict[str, Any],
) -> DravyagunaScore:
    """Evaluate a Dravya or Yoga entity using its constituent RGVV profiles."""
    if str(entity.get("type", "")).lower() == "yoga":
        nbrs = kg.neighborhood(entity["id"], depth=1)
        node_map = {n["id"]: n for n in nbrs["nodes"]}
        constituent_ids = [
            e["target"]
            for e in nbrs["edges"]
            if e["source"] == entity["id"] and e["relation"] == "CONTAINS_DRAVYA"
        ]
        profiles = [
            _dravya_profile_from_dict(node_map[cid])
            for cid in constituent_ids
            if cid in node_map
        ]
        if profiles:
            return evaluator.evaluate_formulation(
                profiles, name=str(entity.get("name", entity["id"]))
            )
    return evaluator.evaluate(_dravya_profile_from_dict(entity))


def _serialize_advisory(advisory: ChikitsaAdvisory) -> Dict[str, Any]:
    """Serialize ChikitsaAdvisory into a JSON-compatible dict."""
    return {
        "candidate_dravya": advisory.candidate_dravya,
        "contraindication": advisory.contraindication.value,
        "warnings": list(advisory.warnings),
        "recommended_anupana": advisory.recommended_anupana,
        "chain": list(advisory.chain),
        "prakriti_compatible": advisory.prakriti_compatible,
        "reasoning": advisory.reasoning,
    }


def _serialize_gate(gate: ConvergenceGateResult) -> Dict[str, Any]:
    """Serialize ConvergenceGateResult into a JSON-compatible dict."""
    return {
        "is_satisfied": gate.is_satisfied,
        "is_safe": gate.is_safe,
        "contraindication": gate.contraindication.value,
        "tridosha_balancing": gate.tridosha_balancing,
        "warnings": list(gate.warnings),
        "recommended_anupana": gate.recommended_anupana,
        "chain": list(gate.chain),
    }


def _serialize_staged_triple(
    triple: StagedTriple, triple_id: Optional[int] = None
) -> Dict[str, Any]:
    """Serialize a StagedTriple with its assigned SQLite triple ID."""
    payload: Dict[str, Any] = {
        "subject_id": triple.subject_id,
        "predicate": triple.predicate,
        "object_id": triple.object_id,
        "epistemic_type": triple.epistemic_type.value,
        "provenance_uri": triple.provenance_uri,
        "confidence": triple.confidence,
        "grounded": triple.grounded,
        "validation_errors": list(triple.validation_errors),
    }
    if triple_id is not None:
        payload["id"] = triple_id
    return payload


def _resolve_entity_in_kg(
    kg: AyurvedaKnowledgeGraph, identifier: str
) -> Optional[Dict[str, Any]]:
    """Resolve an entity by exact node ID or ontology search."""
    ident = identifier.strip()
    if not ident:
        return None
    if ident in kg.graph:
        return kg._node_record(ident)
    matches = kg.search(query=ident, limit=1)
    return matches[0] if matches else None


def create_app(
    host: str = "127.0.0.1",
    port: int = 0,
    db_path: str = ":memory:",
) -> ThreadingHTTPServer:
    """Create and start the Ayurveda Knowledge Graph HTTP server."""
    actor = _KGActor(db_path=db_path)
    auth = _AuthStore()
    evaluator = DravyagunaEvaluator()
    reasoner = ChikitsaReasoner()
    composer = AyurvedaInvariantComposer(evaluator, reasoner)
    pipeline = SanskritPipeline()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send_bytes(
            self,
            code: int,
            content_type: str,
            data: bytes,
            extra_headers: Optional[List[Tuple[str, str]]] = None,
        ) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            if extra_headers:
                for name, value in extra_headers:
                    self.send_header(name, value)
            self.end_headers()
            self.wfile.write(data)

        def _send_json(
            self,
            code: int,
            body: Any,
            extra_headers: Optional[List[Tuple[str, str]]] = None,
        ) -> None:
            self._send_bytes(
                code,
                "application/json; charset=utf-8",
                json.dumps(body).encode("utf-8"),
                extra_headers=extra_headers,
            )

        def _send_text(self, code: int, content_type: str, text: str) -> None:
            self._send_bytes(code, content_type, text.encode("utf-8"))

        def _read_json(self) -> Dict[str, Any]:
            raw_len = self.headers.get("Content-Length", "0") or "0"
            try:
                length = int(raw_len)
            except ValueError as exc:
                raise ValueError("Invalid Content-Length header") from exc
            if length <= 0:
                return {}
            try:
                raw = self.rfile.read(length).decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ValueError("Request body must be valid UTF-8") from exc
            if not raw.strip():
                return {}
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSON payload: {exc}") from exc
            if not isinstance(parsed, dict):
                raise ValueError("JSON body must be an object")
            return parsed

        def _require_roles(
            self, allowed_roles: Tuple[str, ...]
        ) -> Optional[Dict[str, str]]:
            user = auth.resolve_user(self.headers)
            if not user:
                self._send_json(401, {"error": "Authentication required"})
                return None
            if user["role"] not in allowed_roles:
                self._send_json(
                    403,
                    {
                        "error": (
                            f"Role {user['role']} forbidden; "
                            f"requires {' or '.join(allowed_roles)}"
                        )
                    },
                )
                return None
            return user

        def _serve_static(self, path: str) -> None:
            if not _REACT_DIST.exists():
                self._send_json(404, {"error": "Not found"})
                return
            rel = "index.html" if path in ("/", "") else path.lstrip("/")
            dist_root = _REACT_DIST.resolve()
            target = (dist_root / rel).resolve()
            if not target.is_file() and "." not in rel:
                target = (dist_root / "index.html").resolve()
            if target.is_file() and target.is_relative_to(dist_root):
                ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
                self._send_bytes(200, ctype, target.read_bytes())
                return
            self._send_json(404, {"error": "Not found"})

        # --- GET handlers ---

        def _get_health(self, _qs: Dict[str, List[str]]) -> None:
            info = actor.call(
                lambda kg: {
                    "stats": kg.stats(),
                    "ontology_entities": len(kg._ontology_index.list_entities()),
                }
            )
            self._send_json(200, {"status": "ok", **info})

        def _get_auth_me(self, _qs: Dict[str, List[str]]) -> None:
            user = auth.resolve_user(self.headers)
            if user:
                self._send_json(200, {"authenticated": True, **user})
                return
            self._send_json(
                200, {"authenticated": False, "username": None, "role": None}
            )

        def _get_kg_search(self, qs: Dict[str, List[str]]) -> None:
            q = qs.get("q", [""])[0]
            entity_type = qs.get("type", [None])[0] or None
            try:
                limit = int(qs.get("limit", ["50"])[0])
            except ValueError:
                self._send_json(400, {"error": "limit must be an integer"})
                return
            results = actor.call(
                lambda kg: kg.search(query=q, entity_type=entity_type, limit=limit)
            )
            self._send_json(200, {"results": results})

        def _get_kg_neighborhood(self, qs: Dict[str, List[str]]) -> None:
            node_id = qs.get("id", [""])[0].strip()
            if not node_id:
                self._send_json(400, {"error": "Query parameter 'id' is required"})
                return
            try:
                depth = int(qs.get("depth", ["1"])[0])
            except ValueError:
                self._send_json(400, {"error": "depth must be an integer"})
                return
            data = actor.call(lambda kg: kg.neighborhood(node_id, depth=depth))
            self._send_json(200, data)

        def _get_dravyaguna_list(self, _qs: Dict[str, List[str]]) -> None:
            def _list_items(kg: AyurvedaKnowledgeGraph) -> List[Dict[str, Any]]:
                entities = kg.search(entity_type="Dravya", limit=500) + kg.search(
                    entity_type="Yoga", limit=500
                )
                return [
                    {
                        **ent,
                        "score": _serialize_dravyaguna_score(
                            _evaluate_entity_rgvv(kg, evaluator, ent)
                        ),
                    }
                    for ent in entities
                ]

            self._send_json(200, {"items": actor.call(_list_items)})

        def _get_sanskrit_staged(self, qs: Dict[str, List[str]]) -> None:
            raw_status = qs.get("status", ["STAGED"])[0]
            status_filter = None if raw_status.lower() == "all" else raw_status
            items = actor.call(lambda kg: kg.list_staged(status=status_filter))
            self._send_json(200, {"items": items})

        def _get_export_cypher(self, _qs: Dict[str, List[str]]) -> None:
            self._send_text(
                200, "text/plain; charset=utf-8", actor.call(lambda kg: kg.export_cypher())
            )

        def _get_export_turtle(self, _qs: Dict[str, List[str]]) -> None:
            self._send_text(
                200, "text/turtle; charset=utf-8", actor.call(lambda kg: kg.export_turtle())
            )

        # --- POST handlers ---

        def _post_auth_login(self, payload: Dict[str, Any]) -> None:
            res = auth.login(
                str(payload.get("username", "")), str(payload.get("password", ""))
            )
            if not res:
                self._send_json(401, {"error": "Invalid credentials"})
                return
            token, user = res
            cookie = f"svts_session={token}; Path=/; HttpOnly; SameSite=Lax"
            self._send_json(
                200,
                {"authenticated": True, **user},
                extra_headers=[("Set-Cookie", cookie)],
            )

        def _post_auth_logout(self, _payload: Dict[str, Any]) -> None:
            token = auth.session_token_from_headers(self.headers)
            auth.logout(token)
            self._send_json(
                200,
                {"authenticated": False, "username": None, "role": None},
                extra_headers=[
                    (
                        "Set-Cookie",
                        "svts_session=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax",
                    )
                ],
            )

        def _post_dravyaguna_evaluate(self, payload: Dict[str, Any]) -> None:
            raw_profiles = payload.get("profiles")
            if raw_profiles is not None:
                if not isinstance(raw_profiles, list) or not raw_profiles:
                    self._send_json(
                        400, {"error": "'profiles' must be a non-empty list of objects"}
                    )
                    return
                if not all(isinstance(p, dict) for p in raw_profiles):
                    self._send_json(
                        400, {"error": "Each item in 'profiles' must be an object"}
                    )
                    return
                profiles = [_dravya_profile_from_dict(p) for p in raw_profiles]
                score = evaluator.evaluate_formulation(
                    profiles, name=str(payload.get("name", "Yoga"))
                )
                self._send_json(200, _serialize_dravyaguna_score(score))
                return

            ent_id = str(payload.get("id", payload.get("dravya_id", ""))).strip()
            has_rgvv = any(
                k in payload
                for k in ("rasa", "rasas", "guna", "gunas", "virya", "vipaka", "dosha_karma")
            )
            if ent_id and not has_rgvv:
                entity = actor.call(lambda kg: _resolve_entity_in_kg(kg, ent_id))
                if not entity:
                    self._send_json(404, {"error": f"Unknown Dravya or Yoga: {ent_id}"})
                    return
                score = actor.call(lambda kg: _evaluate_entity_rgvv(kg, evaluator, entity))
            else:
                score = evaluator.evaluate(_dravya_profile_from_dict(payload))
            self._send_json(200, _serialize_dravyaguna_score(score))

        def _post_chikitsa_advise(self, payload: Dict[str, Any]) -> None:
            candidate = str(payload.get("candidate_dravya", "")).strip()
            entity = (
                actor.call(lambda kg: _resolve_entity_in_kg(kg, candidate))
                if candidate
                else None
            )
            if entity:
                profile = _dravya_profile_from_dict(entity)
                score = actor.call(lambda kg: _evaluate_entity_rgvv(kg, evaluator, entity))
                eff_virya = str(payload.get("dravya_virya") or profile.virya)
                eff_karma = (
                    payload.get("dravya_dosha_karma")
                    if isinstance(payload.get("dravya_dosha_karma"), dict)
                    else score.net_scores
                )
            else:
                profile = _dravya_profile_from_dict(
                    {
                        "id": candidate or "dravya:candidate",
                        "name": candidate or "Candidate Dravya",
                        "virya": payload.get("dravya_virya", ""),
                        "dosha_karma": payload.get("dravya_dosha_karma"),
                        "rasas": payload.get("rasas", payload.get("rasa", ())),
                        "gunas": payload.get("gunas", payload.get("guna", ())),
                        "vipaka": payload.get("vipaka", ""),
                    }
                )
                eff_virya = profile.virya
                eff_karma = profile.dosha_karma

            case = ClinicalCase(
                prakriti=str(payload.get("prakriti", "")),
                aggravated_doshas=_as_tuple(payload.get("aggravated_doshas")),
                nidanas=_as_tuple(payload.get("nidanas")),
                samprapti=str(payload.get("samprapti", "")),
                lakshanas=_as_tuple(payload.get("lakshanas")),
                roga=str(payload.get("roga", "")),
                candidate_dravya=candidate or profile.id,
                dravya_virya=eff_virya,
                dravya_dosha_karma=eff_karma,
                anupana=str(payload.get("anupana", "")),
                apathya_conditions=_as_tuple(payload.get("apathya_conditions")),
                patient_conditions=_as_tuple(payload.get("patient_conditions")),
            )
            advisory = reasoner.evaluate_case(case)
            gate = composer.evaluate_2i_chikitsa_gate(case, profile)
            self._send_json(
                200,
                {
                    "advisory": _serialize_advisory(advisory),
                    "convergence_gate": _serialize_gate(gate),
                },
            )

        def _post_sanskrit_ingest(self, payload: Dict[str, Any]) -> None:
            if not self._require_roles(("Scholar", "Curator")):
                return
            text = str(payload.get("text", "")).strip()
            if not text:
                self._send_json(400, {"error": "Field 'text' is required"})
                return
            corpus = str(payload.get("corpus", "charaka")).strip() or "charaka"
            section = str(payload.get("section", "sutra")).strip() or "sutra"
            verse = str(payload.get("verse", "1.1")).strip() or "1.1"

            result = pipeline.run_verse(
                text=text, corpus=corpus, section=section, verse=verse
            )

            def _stage_all(kg: AyurvedaKnowledgeGraph) -> List[Dict[str, Any]]:
                return [
                    _serialize_staged_triple(tr, triple_id=kg.stage_triple(tr))
                    for tr in result.staged_triples
                ]

            staged_triples = actor.call(_stage_all)
            self._send_json(
                200,
                {
                    "uri_prefix": result.uri_prefix,
                    "slp1_text": result.slp1_text,
                    "tokens": [asdict(t) for t in result.tokens],
                    "staged_triples": staged_triples,
                },
            )

        def _post_sanskrit_approve(self, payload: Dict[str, Any]) -> None:
            if not self._require_roles(("Curator",)):
                return
            action = str(payload.get("action", "")).strip().lower()
            if action not in ("approve", "reject"):
                self._send_json(
                    400, {"error": "Field 'action' must be 'approve' or 'reject'"}
                )
                return
            raw_tid = payload.get("triple_id")
            if isinstance(raw_tid, bool):
                self._send_json(400, {"error": "Field 'triple_id' must be an integer"})
                return
            try:
                triple_id = int(raw_tid)  # type: ignore[arg-type]
            except (TypeError, ValueError):
                self._send_json(400, {"error": "Field 'triple_id' must be an integer"})
                return
            reason = str(payload.get("reason", ""))
            try:
                updated = actor.call(
                    lambda kg: (
                        kg.approve_staged_triple(triple_id)
                        if action == "approve"
                        else kg.reject_staged_triple(triple_id, reason=reason)
                    )
                )
            except ValueError as exc:
                self._send_json(404, {"error": str(exc)})
                return
            self._send_json(200, updated)

        # --- HTTP dispatch ---

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            qs = parse_qs(parsed.query)
            routes: Dict[str, Callable[[Dict[str, List[str]]], None]] = {
                "/api/health": self._get_health,
                "/api/auth/me": self._get_auth_me,
                "/api/kg/search": self._get_kg_search,
                "/api/kg/neighborhood": self._get_kg_neighborhood,
                "/api/dravyaguna/list": self._get_dravyaguna_list,
                "/api/sanskrit/staged": self._get_sanskrit_staged,
                "/api/export/cypher": self._get_export_cypher,
                "/api/export/turtle": self._get_export_turtle,
            }
            handler = routes.get(parsed.path)
            if handler:
                handler(qs)
                return
            self._serve_static(parsed.path)

        def do_POST(self) -> None:
            path = urlparse(self.path).path
            routes: Dict[str, Callable[[Dict[str, Any]], None]] = {
                "/api/auth/login": self._post_auth_login,
                "/api/auth/logout": self._post_auth_logout,
                "/api/dravyaguna/evaluate": self._post_dravyaguna_evaluate,
                "/api/chikitsa/advise": self._post_chikitsa_advise,
                "/api/sanskrit/ingest": self._post_sanskrit_ingest,
                "/api/sanskrit/approve": self._post_sanskrit_approve,
            }
            handler = routes.get(path)
            if not handler:
                self._send_json(404, {"error": f"Unknown endpoint {path}"})
                return
            try:
                payload = self._read_json()
                handler(payload)
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})

    class _AyurvedaHTTPServer(ThreadingHTTPServer):
        def server_close(self) -> None:
            try:
                super().server_close()
            finally:
                actor.close()

    server = _AyurvedaHTTPServer((host, port), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def main() -> None:
    """CLI entrypoint for launching the Ayurveda Knowledge Graph server."""
    parser = argparse.ArgumentParser(
        description="Run the Ayurveda Knowledge Graph HTTP server."
    )
    parser.add_argument("--host", default="127.0.0.1", help="Bind host")
    parser.add_argument("--port", type=int, default=8030, help="Bind port")
    parser.add_argument(
        "--db-path", default=":memory:", help="SQLite database path or :memory:"
    )
    args = parser.parse_args()

    srv = create_app(host=args.host, port=args.port, db_path=args.db_path)
    bound_host, bound_port = srv.server_address[:2]
    print(f"Ayurveda KG server listening on http://{bound_host}:{bound_port}")
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        srv.shutdown()
        srv.server_close()


if __name__ == "__main__":
    main()
