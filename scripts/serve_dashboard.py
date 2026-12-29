#!/usr/bin/env python3
"""Optional local HTTP and Server-Sent Events (SSE) server for live dashboard and design CRUD."""

from __future__ import annotations

import argparse
import hmac
import ipaddress
import json
import logging
import queue
import secrets
import socket
import sys
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scripts import __version__
from scripts.antenna_catalog import (
    AntennaDesignerError,
    AssetError,
    DataFormatError,
    OutputError,
    ValidationError,
    load_catalog,
    loads_strict_json,
    validate_config,
)
from scripts.dashboard_builder import _safe_json_for_script, build_dashboard_payload, render_dashboard_html
from scripts.design_store import (
    DesignConflictError,
    DesignNotFoundError,
    DesignReadOnlyError,
    KIND_DESIGN,
    MAX_IMPORT_BYTES,
    build_bundle_export,
    delete_custom_design,
    get_design,
    import_designs,
    list_designs,
    load_json_file,
    resolve_designs_dir,
    save_custom_design,
    strip_runtime_fields,
)
from scripts.em_physics import compute_height_sweep, simulate_antenna
from scripts.exporters import write_text_file
from scripts.theme_detect import detect_system_theme

MAX_BODY_BYTES = 64 * 1024
MAX_AUTH_BODY_BYTES = 1024
MAX_IMPORT_BODY_BYTES = MAX_IMPORT_BYTES
MAX_SIM_CACHE = 32
SIM_CACHE_TTL_S = 1800.0
BOOTSTRAP_TOKEN_TTL_S = 600.0
MAX_CONCURRENT_REQUESTS = 64
MAX_SSE_SUBSCRIBERS = 32
REQUEST_TIMEOUT_S = 10.0
SSE_POLL_INTERVAL_S = 5.0
SSE_HEARTBEAT_TICKS = 4
LOGGER = logging.getLogger("antenna_designer.server")
_ALLOWED_METHODS = frozenset({"GET", "POST", "PUT", "DELETE", "HEAD", "OPTIONS"})
_FIXED_LOG_ROUTES = frozenset(
    {
        "/",
        "/dashboard.html",
        "/auth",
        "/health",
        "/events",
        "/api/catalog",
        "/api/designs",
        "/api/designs/export",
        "/api/designs/import",
        "/api/simulate",
        "/api/height-sweep",
    }
)
_AUTH_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
    "base-uri 'none'; frame-ancestors 'none'; object-src 'none'"
)
_UNLOCK_HTML_TMPL = (
    "<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\">"
    "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
    "<title>Antenna Designer - Unlock Session</title>"
    "<style>body{font-family:system-ui,sans-serif;background:#FAFAF9;color:#1C1917;"
    "display:grid;place-items:center;min-height:100vh;margin:0;padding:16px}"
    "main{background:#FFF;border:1px solid #E7E5E4;border-radius:10px;padding:24px;"
    "max-width:420px;width:100%}h1{font-size:18px;margin:0 0 8px}p{font-size:14px;"
    "color:#57534E;margin:0 0 16px}label{display:block;font-size:13px;font-weight:600;"
    "margin-bottom:6px}input{width:100%;box-sizing:border-box;padding:8px 10px;"
    "border:1px solid #D6D3D1;border-radius:6px;font:14px monospace;margin-bottom:12px}"
    "button{background:#0D9488;color:#FFF;border:0;border-radius:6px;padding:9px 14px;"
    "font-size:14px;font-weight:600;cursor:pointer}.err{color:#E11D48;font-size:13px;"
    "margin:0 0 12px}</style></head><body><main><h1>Unlock Antenna Designer</h1>"
    "<p>Enter the single-use bootstrap token shown in your terminal or token file.</p>"
    "__ERR__<form method=\"POST\" action=\"/auth\">"
    "<label for=\"token\">Bootstrap Token</label>"
    "<input id=\"token\" name=\"token\" type=\"password\" autocomplete=\"off\" required autofocus>"
    "<button type=\"submit\">Unlock Dashboard</button></form></main></body></html>"
)


def _route_template(raw_path: str) -> str:
    path = urlparse(raw_path).path
    if path in _FIXED_LOG_ROUTES:
        return path
    if path.startswith("/api/designs/"):
        return "/api/designs/<id>"
    return "<other>"


def _render_unlock_page(error_msg: str | None = None) -> bytes:
    err_html = f'<p class="err">{error_msg}</p>' if error_msg else ""
    return _UNLOCK_HTML_TMPL.replace("__ERR__", err_html, 1).encode("utf-8")
_BUSY_BODY = b'{"error":"Server busy."}'
_BUSY_RESPONSE = (
    b"HTTP/1.1 503 Service Unavailable\r\n"
    b"Content-Type: application/json; charset=utf-8\r\n"
    b"X-Content-Type-Options: nosniff\r\n"
    b"Connection: close\r\n"
    + f"Content-Length: {len(_BUSY_BODY)}\r\n\r\n".encode("ascii")
    + _BUSY_BODY
)


def validate_loopback_host(host: str) -> str:
    """Allow only loopback bind addresses (127.0.0.1, ::1, other loopback IPs, or localhost)."""
    raw = host.strip()
    if not raw:
        raise ValidationError("Host address cannot be empty; use a loopback address such as 127.0.0.1.")
    if raw.lower() == "localhost":
        return "localhost"
    unwrapped = raw[1:-1] if raw.startswith("[") and raw.endswith("]") else raw
    try:
        addr = ipaddress.ip_address(unwrapped)
    except ValueError as exc:
        raise ValidationError("Invalid --host value; only loopback addresses (127.0.0.1, ::1, localhost) are allowed.") from exc
    if not addr.is_loopback:
        raise ValidationError(
            f"Refusing to bind non-loopback address '{addr}'; the unauthenticated server only binds loopback interfaces."
        )
    return str(addr)


def _allowed_hosts_and_origins(server_address: tuple[Any, ...]) -> tuple[frozenset[str], frozenset[str]]:
    bind_host = str(server_address[0]).strip().lower()
    port = int(server_address[1])
    names = {"127.0.0.1", "localhost", "[::1]"}
    if bind_host:
        names.add(f"[{bind_host}]" if ":" in bind_host and not bind_host.startswith("[") else bind_host)
    hosts = {f"{name}:{port}" for name in names}
    if port == 80:
        hosts |= names
    origins = {f"http://{h}" for h in hosts}
    return frozenset(hosts), frozenset(origins)


@dataclass(slots=True)
class _Subscriber:
    events: queue.Queue[tuple[str, str]]
    closed: threading.Event


class BoundedThreadingHTTPServer(ThreadingHTTPServer):
    """Loopback-only threaded HTTP server with daemon threads and bounded concurrency."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        handler_cls: type[BaseHTTPRequestHandler],
        bind_and_activate: bool = True,
        *,
        max_connections: int = MAX_CONCURRENT_REQUESTS,
    ) -> None:
        clean_host = validate_loopback_host(str(server_address[0]))
        if ":" in clean_host:
            self.address_family = socket.AF_INET6
        self._conn_sem = threading.BoundedSemaphore(max(1, int(max_connections)))
        super().__init__((clean_host, int(server_address[1])), handler_cls, bind_and_activate)

    def process_request(self, request: Any, client_address: Any) -> None:
        if not self._conn_sem.acquire(blocking=False):
            try:
                request.settimeout(1.0)
                request.sendall(_BUSY_RESPONSE)
            except OSError:
                pass
            finally:
                self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._conn_sem.release()
            raise

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._conn_sem.release()


class DashboardState:
    """Thread-safe holder for active simulation, per-design cache, and SSE subscribers."""

    def __init__(
        self,
        initial_raw: dict[str, Any] | None = None,
        *,
        initial_design_id: str | None = None,
        designs_dir: Path | None = None,
        bundle_library: bool = True,
        max_subscribers: int = MAX_SSE_SUBSCRIBERS,
    ) -> None:
        self.catalog = load_catalog()
        self.designs_dir = designs_dir
        self.bundle_library = bundle_library
        self.max_subscribers = max(1, int(max_subscribers))
        self._bootstrap_token: str | None = secrets.token_urlsafe(32)
        self._bootstrap_expires_at: float = time.monotonic() + BOOTSTRAP_TOKEN_TTL_S
        self.session_token: str = secrets.token_urlsafe(32)
        self.api_token: str = secrets.token_urlsafe(32)
        self.sse_token: str = secrets.token_urlsafe(32)
        # Lock ordering: always acquire _store_lock before _lock.
        self._store_lock = threading.Lock()
        self._lock = threading.Lock()
        self._subscribers: list[_Subscriber] = []
        # Maps cfg_key -> (expires_monotonic, source_design_id, simulation_result).
        self._sim_cache: OrderedDict[str, tuple[float, str | None, dict[str, Any]]] = OrderedDict()
        self._system_theme: str = detect_system_theme()
        self._catalog_bytes: bytes = json.dumps(
            self.catalog, separators=(",", ":"), ensure_ascii=True, allow_nan=False
        ).encode("utf-8")
        self._designs_cache: tuple[tuple[bool, int], list[dict[str, Any]]] | None = None
        self._revision: int = 0
        self._store_gen: int = 0
        self._views_invalidated: bool = True
        self.active_design_id: str | None = None
        self._primary_source_id: str | None = None
        self.comparison_design_id: str | None = None
        self.primary: dict[str, Any] = {}
        self.comparison: dict[str, Any] | None = None
        self.payload: dict[str, Any] = {}
        self._payload_json: str = "{}"
        self._payload_script_json: str = "{}"
        self._payload_bytes: bytes = b"{}"
        self._html_bytes: bytes | None = None

        designs: list[dict[str, Any]] | None = None
        if initial_design_id:
            rec = get_design(initial_design_id, self.catalog, designs_dir=self.designs_dir)
            start_raw = dict(rec["config"])
            start_id: str | None = rec["id"]
        elif initial_raw:
            start_raw = dict(initial_raw)
            start_id = None
        else:
            designs = self.get_all_designs()
            if designs:
                start_raw = dict(designs[0]["config"])
                start_id = designs[0]["id"]
            else:
                start_raw = {}
                start_id = None

        # Lazy on-demand simulation: compute only the active design at startup (< 0.5 s)
        # and simulate/cache any other predefined or custom design on first selection.
        self.update(start_raw, design_id=start_id, designs=designs)

    @property
    def bootstrap_token(self) -> str | None:
        with self._lock:
            if self._bootstrap_token is not None and time.monotonic() > self._bootstrap_expires_at:
                self._bootstrap_token = None
            return self._bootstrap_token

    def consume_bootstrap_token(self, candidate: str) -> bool:
        """Verify and consume the single-use bootstrap token (expires after BOOTSTRAP_TOKEN_TTL_S)."""
        now = time.monotonic()
        with self._lock:
            if self._bootstrap_token is None or now > self._bootstrap_expires_at:
                self._bootstrap_token = None
                return False
            if not hmac.compare_digest(candidate, self._bootstrap_token):
                return False
            self._bootstrap_token = None
            return True

    @property
    def html(self) -> str:
        return self.get_html_bytes().decode("utf-8")

    def get_html_bytes(self, *, script_nonce: str | None = None) -> bytes:
        with self._lock:
            invalid = self._views_invalidated or not self.primary
        if invalid:
            with self._store_lock:
                with self._lock:
                    still_invalid = self._views_invalidated or not self.primary
                if still_invalid:
                    designs = self.get_all_designs(force=True)
                    with self._lock:
                        need_sim = not self.primary
                        if not need_sim and self._views_invalidated:
                            self._rebuild_views_locked(designs)
                    if need_sim:
                        if designs:
                            self.update(dict(designs[0]["config"]), design_id=designs[0]["id"], designs=designs)
                        else:
                            self.update({}, design_id=None, designs=designs)
        with self._lock:
            if self._views_invalidated or not self.primary:
                raise DataFormatError("Dashboard view state is unavailable.")
            if script_nonce is None:
                if self._html_bytes is None:
                    rendered = render_dashboard_html(
                        self.primary,
                        self.catalog,
                        payload_script_json=self._payload_script_json,
                        system_theme=self._system_theme,
                        api_token=self.api_token,
                    )
                    self._html_bytes = rendered.encode("utf-8")
                return self._html_bytes
            primary = self.primary
            script_json = self._payload_script_json
            system_theme = self._system_theme
        return render_dashboard_html(
            primary,
            self.catalog,
            payload_script_json=script_json,
            system_theme=system_theme,
            script_nonce=script_nonce,
            api_token=self.api_token,
        ).encode("utf-8")

    @staticmethod
    def _cfg_key(cfg_dict: dict[str, Any]) -> str:
        clean = {k: v for k, v in cfg_dict.items() if k != "compare"}
        return json.dumps(clean, sort_keys=True, separators=(",", ":"), allow_nan=False)

    def _cfg_key_from_raw(self, raw_cfg: dict[str, Any]) -> str | None:
        try:
            cfg, _ = validate_config({k: v for k, v in raw_cfg.items() if k != "compare"}, self.catalog)
            return self._cfg_key(cfg.to_dict())
        except (AntennaDesignerError, TypeError, ValueError):
            return None

    def _designs_dir_sig(self) -> tuple[bool, int]:
        d_dir = resolve_designs_dir(self.designs_dir)
        try:
            return (True, d_dir.stat().st_mtime_ns)
        except OSError:
            return (False, 0)

    def _broadcast_raw(self, event_name: str, data: str) -> None:
        if not self._subscribers:
            return
        stale: list[_Subscriber] = []
        for sub in self._subscribers:
            try:
                sub.events.put_nowait((event_name, data))
            except queue.Full:
                sub.closed.set()
                stale.append(sub)
        for sub in stale:
            self._subscribers.remove(sub)

    def _broadcast(self, event_name: str, obj: Any) -> None:
        if not self._subscribers:
            return
        self._broadcast_raw(event_name, json.dumps(obj, separators=(",", ":"), ensure_ascii=True, allow_nan=False))

    def _rebuild_views_locked(self, designs: list[dict[str, Any]]) -> None:
        self._revision += 1
        # Keep live payloads lean (active design only); app.js caches visited presets locally.
        payload = build_dashboard_payload(
            self.primary,
            self.catalog,
            comparison=self.comparison,
            library_presets={},
            designs=designs,
            active_design_id=self.active_design_id,
            system_theme=self._system_theme,
        )
        payload["revision"] = self._revision
        payload["source_design_id"] = self._primary_source_id
        self.payload = payload
        self._payload_json = json.dumps(payload, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
        self._payload_script_json = _safe_json_for_script(payload)
        self._payload_bytes = self._payload_json.encode("utf-8")
        self._html_bytes = None
        self._views_invalidated = False

    def _clear_rendered_views_locked(self) -> None:
        self.payload = {}
        self._payload_json = "{}"
        self._payload_script_json = "{}"
        self._payload_bytes = b"{}"
        self._html_bytes = None
        self._views_invalidated = True

    def _invalidate_after_mutation_locked(
        self,
        evict_map: dict[str, str | None],
        *,
        clear_all_if_missing_key: bool = True,
    ) -> tuple[bool, bool, str | None]:
        """Bump generation and wipe cached state before rescanning designs_dir."""
        self._store_gen += 1
        self._designs_cache = None
        for did, old_key in evict_map.items():
            self._evict_design_cache_locked(did, old_key, clear_all_if_missing_key=clear_all_if_missing_key)
        comp_cleared = False
        if self.comparison_design_id in evict_map:
            self.comparison = None
            self.comparison_design_id = None
            comp_cleared = True
        matched_active: str | None = None
        if self.active_design_id in evict_map:
            matched_active = self.active_design_id
        elif self._primary_source_id in evict_map:
            matched_active = self._primary_source_id
        if matched_active is not None:
            self.primary = {}
            self.active_design_id = None
            self._primary_source_id = None
        self._clear_rendered_views_locked()
        return matched_active is not None, comp_cleared, matched_active

    def _finalize_mutation_views(self, designs: list[dict[str, Any]], *, comp_cleared: bool) -> None:
        with self._lock:
            self._rebuild_views_locked(designs)
            if comp_cleared:
                self._broadcast_raw("simulation", self._payload_json)
            else:
                self._broadcast("designs", {"designs": designs, "active_design_id": self.active_design_id})

    def _prune_expired_cache_locked(self, now: float) -> None:
        expired = [k for k, (exp, _, _) in self._sim_cache.items() if now > exp]
        for k in expired:
            del self._sim_cache[k]

    def _evict_design_cache_locked(
        self, design_id: str, cfg_key: str | None, *, clear_all_if_missing_key: bool = False
    ) -> None:
        if clear_all_if_missing_key and cfg_key is None:
            self._sim_cache.clear()
            return
        to_drop = [k for k, (_, src_id, _) in self._sim_cache.items() if k == cfg_key or src_id == design_id]
        for k in to_drop:
            del self._sim_cache[k]

    def update(
        self,
        raw: dict[str, Any],
        *,
        design_id: str | None = None,
        designs: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            start_gen = self._store_gen
        req = dict(raw)
        source_design_id: str | None = design_id
        if design_id is None and req.get("design_id") is not None:
            requested_id = req.pop("design_id")
            if not isinstance(requested_id, str):
                raise ValidationError("Field 'design_id' must be a string.")
            rec = get_design(requested_id, self.catalog, designs_dir=self.designs_dir)
            has_overrides = any(k != "compare_design_id" for k in req)
            merged = {**rec["config"], **req}
            source_design_id = rec["id"]
            design_id = None if has_overrides else rec["id"]
        else:
            req.pop("design_id", None)
            merged = req

        compare_design_id = merged.pop("compare_design_id", None)
        if compare_design_id is not None and not isinstance(compare_design_id, str):
            raise ValidationError("Field 'compare_design_id' must be a string.")
        config, compare_raw = validate_config(merged, self.catalog)
        resolved_compare_id: str | None = None
        if compare_design_id:
            comp_rec = get_design(compare_design_id, self.catalog, designs_dir=self.designs_dir)
            compare_raw = {k: v for k, v in comp_rec["config"].items() if k != "compare"}
            resolved_compare_id = comp_rec["id"]

        cfg_key = self._cfg_key(config.to_dict())
        primary: dict[str, Any] | None = None
        now = time.monotonic()
        if compare_raw is None:
            with self._lock:
                entry = self._sim_cache.get(cfg_key)
                if entry is not None:
                    exp, _, cached_res = entry
                    if now <= exp:
                        self._sim_cache.move_to_end(cfg_key)
                        primary = cached_res
                    else:
                        del self._sim_cache[cfg_key]
        if primary is None:
            primary = simulate_antenna(config, self.catalog, include_exports=True, include_height_sweep=True)
        comparison = None
        if compare_raw is not None:
            comp_merged = {**config.to_dict(), **compare_raw}
            if "height_m" not in compare_raw and compare_raw.get("antenna_type") == "vertical":
                comp_merged["height_m"] = 0.0
            comp_cfg, _ = validate_config(comp_merged, self.catalog, strict_regulatory=False)
            comparison = simulate_antenna(comp_cfg, self.catalog, include_exports=False)

        design_list = designs if designs is not None else self.get_all_designs()
        commit_now = time.monotonic()
        with self._lock:
            # Discard stale in-flight simulations that raced with a concurrent delete or overwrite.
            if self._store_gen != start_gen:
                return self.payload
            self.primary = primary
            self.comparison = comparison
            self.comparison_design_id = resolved_compare_id
            self.active_design_id = design_id
            self._primary_source_id = source_design_id
            if self.bundle_library:
                self._prune_expired_cache_locked(commit_now)
                self._sim_cache[cfg_key] = (commit_now + SIM_CACHE_TTL_S, source_design_id, primary)
                self._sim_cache.move_to_end(cfg_key)
                while len(self._sim_cache) > MAX_SIM_CACHE:
                    self._sim_cache.popitem(last=False)
            self._rebuild_views_locked(design_list)
            self._broadcast_raw("simulation", self._payload_json)
            return self.payload

    def height_sweep_for(self, raw: dict[str, Any]) -> dict[str, Any] | None:
        req = dict(raw)
        if req.get("design_id") is not None:
            requested_id = req.pop("design_id")
            if not isinstance(requested_id, str):
                raise ValidationError("Field 'design_id' must be a string.")
            rec = get_design(requested_id, self.catalog, designs_dir=self.designs_dir)
            req = {**rec["config"], **req}
        else:
            req.pop("design_id", None)
        req.pop("compare_design_id", None)
        config, _ = validate_config({k: v for k, v in req.items() if k != "compare"}, self.catalog)
        return compute_height_sweep(config, self.catalog)

    def get_all_designs(self, *, force: bool = False) -> list[dict[str, Any]]:
        sig = self._designs_dir_sig()
        with self._lock:
            start_gen = self._store_gen
            if not force and self._designs_cache is not None and self._designs_cache[0] == sig:
                return self._designs_cache[1]
        designs = list_designs(self.catalog, designs_dir=self.designs_dir)
        with self._lock:
            if self._store_gen == start_gen:
                self._designs_cache = (sig, designs)
        return designs

    def save_design(
        self,
        raw_record: dict[str, Any],
        *,
        overwrite: bool,
        simulate: bool,
        reset_created_utc: bool = False,
    ) -> dict[str, Any]:
        with self._store_lock:
            old_key: str | None = None
            raw_id = raw_record.get("id") if isinstance(raw_record, dict) else None
            if overwrite and isinstance(raw_id, str):
                try:
                    prev = get_design(raw_id, self.catalog, designs_dir=self.designs_dir)
                    if not prev["readonly"]:
                        old_key = self._cfg_key_from_raw(prev["config"])
                except AntennaDesignerError:
                    pass
            saved = save_custom_design(
                raw_record,
                self.catalog,
                designs_dir=self.designs_dir,
                overwrite=overwrite,
                reset_created_utc=reset_created_utc,
            )
            evict_map = {saved["id"]: old_key} if overwrite else {}
            with self._lock:
                primary_cleared, comp_cleared, _ = self._invalidate_after_mutation_locked(
                    evict_map, clear_all_if_missing_key=overwrite
                )
                has_primary = bool(self.primary)
            designs = self.get_all_designs(force=True)
            if simulate or primary_cleared or not has_primary:
                payload = self.update(dict(saved["config"]), design_id=saved["id"], designs=designs)
                return {"design": saved, "designs": designs, "payload": payload}
            self._finalize_mutation_views(designs, comp_cleared=comp_cleared)
            return {"design": saved, "designs": designs}

    def update_design(self, design_id: str, raw_record: dict[str, Any], *, simulate: bool) -> dict[str, Any]:
        with self._store_lock:
            existing = get_design(design_id, self.catalog, designs_dir=self.designs_dir)
            if existing["readonly"]:
                raise DesignReadOnlyError(
                    f"Design '{existing['id']}' is a read-only predefined design. Duplicate it to save changes."
                )
            if raw_record.get("id") not in (None, "", existing["id"]):
                raise ValidationError("Body 'id' must match the URL design ID.")
            old_key = self._cfg_key_from_raw(existing["config"])
            saved = save_custom_design(
                {**raw_record, "id": existing["id"]},
                self.catalog,
                designs_dir=self.designs_dir,
                overwrite=True,
            )
            with self._lock:
                primary_cleared, comp_cleared, _ = self._invalidate_after_mutation_locked(
                    {existing["id"]: old_key}, clear_all_if_missing_key=True
                )
                has_primary = bool(self.primary)
            designs = self.get_all_designs(force=True)
            if simulate or primary_cleared or not has_primary:
                payload = self.update(dict(saved["config"]), design_id=saved["id"], designs=designs)
                return {"design": saved, "designs": designs, "payload": payload}
            self._finalize_mutation_views(designs, comp_cleared=comp_cleared)
            return {"design": saved, "designs": designs}

    def delete_design(self, design_id: str) -> dict[str, Any]:
        with self._store_lock:
            evict_key: str | None = None
            try:
                existing = get_design(design_id, self.catalog, designs_dir=self.designs_dir)
                if not existing["readonly"]:
                    evict_key = self._cfg_key_from_raw(existing["config"])
            except AntennaDesignerError:
                pass
            removed = delete_custom_design(design_id, self.catalog, designs_dir=self.designs_dir)
            with self._lock:
                primary_cleared, comp_cleared, _ = self._invalidate_after_mutation_locked(
                    {design_id: evict_key}, clear_all_if_missing_key=True
                )
                has_primary = bool(self.primary)
            designs = self.get_all_designs(force=True)
            if primary_cleared or not has_primary:
                if designs:
                    payload = self.update(dict(designs[0]["config"]), design_id=designs[0]["id"], designs=designs)
                else:
                    payload = self.update({}, design_id=None, designs=designs)
                return {"deleted": design_id, "path": str(removed.name), "designs": designs, "payload": payload}
            self._finalize_mutation_views(designs, comp_cleared=comp_cleared)
            return {"deleted": design_id, "path": str(removed.name), "designs": designs}

    def import_bundle(self, raw_obj: Any, *, conflict: str = "rename") -> dict[str, Any]:
        with self._store_lock:
            old_keys: dict[str, str | None] = {}
            if conflict == "overwrite":
                for rec in self.get_all_designs():
                    if not rec["readonly"]:
                        old_keys[rec["id"]] = self._cfg_key_from_raw(rec["config"])
            saved = import_designs(raw_obj, self.catalog, conflict=conflict, designs_dir=self.designs_dir)
            saved_by_id = {r["id"]: r for r in saved}
            evict_map = (
                {rec["id"]: old_keys[rec["id"]] for rec in saved if rec["id"] in old_keys}
                if conflict == "overwrite"
                else {}
            )
            with self._lock:
                _, comp_cleared, matched_active = self._invalidate_after_mutation_locked(
                    evict_map, clear_all_if_missing_key=True
                )
                has_primary = bool(self.primary)
            designs = self.get_all_designs(force=True)
            if matched_active is not None:
                rec = saved_by_id[matched_active]
                self.update(dict(rec["config"]), design_id=rec["id"], designs=designs)
            elif not has_primary:
                if designs:
                    self.update(dict(designs[0]["config"]), design_id=designs[0]["id"], designs=designs)
                else:
                    self.update({}, design_id=None, designs=designs)
            else:
                self._finalize_mutation_views(designs, comp_cleared=comp_cleared)
            return {"imported": [r["id"] for r in saved], "count": len(saved), "designs": designs}

    def subscribe(self) -> _Subscriber | None:
        with self._lock:
            if len(self._subscribers) >= self.max_subscribers:
                return None
            sub = _Subscriber(events=queue.Queue(maxsize=8), closed=threading.Event())
            self._subscribers.append(sub)
            return sub

    def unsubscribe(self, sub: _Subscriber) -> None:
        sub.closed.set()
        with self._lock:
            if sub in self._subscribers:
                self._subscribers.remove(sub)


def _public_error(exc: AntennaDesignerError) -> tuple[int, str]:
    if isinstance(exc, DesignReadOnlyError):
        return int(HTTPStatus.FORBIDDEN), str(exc)
    if isinstance(exc, DesignNotFoundError):
        return int(HTTPStatus.NOT_FOUND), str(exc)
    if isinstance(exc, DesignConflictError):
        return int(HTTPStatus.CONFLICT), str(exc)
    if isinstance(exc, ValidationError):
        return int(HTTPStatus.BAD_REQUEST), str(exc)
    if isinstance(exc, OutputError):
        LOGGER.warning("Server output error (%s)", type(exc).__name__)
        return int(HTTPStatus.INTERNAL_SERVER_ERROR), "Failed to persist design data."
    if isinstance(exc, AssetError):
        LOGGER.warning("Server asset error (%s)", type(exc).__name__)
        return int(HTTPStatus.INTERNAL_SERVER_ERROR), "Server asset error."
    if isinstance(exc, DataFormatError):
        LOGGER.warning("Server data format error (%s)", type(exc).__name__)
        return int(HTTPStatus.INTERNAL_SERVER_ERROR), "Stored design data is invalid."
    LOGGER.warning("Unhandled server error (%s)", type(exc).__name__)
    return int(HTTPStatus.INTERNAL_SERVER_ERROR), "Internal server error."


def _status_for_error(exc: AntennaDesignerError) -> int:
    return _public_error(exc)[0]


def make_handler(state: DashboardState) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        timeout = REQUEST_TIMEOUT_S

        def log_request(self, code: int | str = "-", size: int | str = "-") -> None:
            raw_cmd = str(getattr(self, "command", "-"))
            safe_cmd = raw_cmd if raw_cmd in _ALLOWED_METHODS else "OTHER"
            status = code.value if isinstance(code, HTTPStatus) else (code if isinstance(code, int) else "-")
            LOGGER.info("%s %s %s", safe_cmd, _route_template(getattr(self, "path", "")), status)

        def log_error(self, format: str, *args: Any) -> None:  # noqa: A002
            code = args[0].value if args and isinstance(args[0], HTTPStatus) else (args[0] if args and isinstance(args[0], int) else "error")
            LOGGER.warning("HTTP protocol error (status=%s)", code)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            code = args[0].value if args and isinstance(args[0], HTTPStatus) else (args[0] if args and isinstance(args[0], int) else "-")
            LOGGER.info("HTTP event (code=%s)", code)

        def _send_security_headers(self, *, csp: str | None = None) -> None:
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            if csp is not None:
                self.send_header("Content-Security-Policy", csp)

        def _send_bytes(
            self,
            body: bytes,
            content_type: str,
            status: int = HTTPStatus.OK,
            *,
            download_name: str | None = None,
            csp: str | None = None,
            extra_headers: list[tuple[str, str]] | None = None,
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self._send_security_headers(csp=csp)
            if download_name:
                self.send_header("Content-Disposition", f'attachment; filename="{download_name}"')
            if extra_headers:
                for hdr_name, hdr_val in extra_headers:
                    self.send_header(hdr_name, hdr_val)
            self.end_headers()
            self.wfile.write(body)

        def _send_json(
            self, obj: Any, status: int = HTTPStatus.OK, *, download_name: str | None = None
        ) -> None:
            indent = 2 if download_name else None
            sep = None if download_name else (",", ":")
            try:
                encoded = json.dumps(obj, indent=indent, separators=sep, ensure_ascii=True, allow_nan=False)
            except (TypeError, ValueError) as exc:
                LOGGER.warning("JSON serialization error (%s)", type(exc).__name__)
                self._send_bytes(
                    b'{"error":"Internal serialization error."}',
                    "application/json; charset=utf-8",
                    status=HTTPStatus.INTERNAL_SERVER_ERROR,
                )
                return
            body = (encoded + ("\n" if download_name else "")).encode("utf-8")
            self._send_bytes(body, "application/json; charset=utf-8", status=status, download_name=download_name)

        def _send_error_exc(self, exc: AntennaDesignerError) -> None:
            status, message = _public_error(exc)
            self._send_json({"error": message}, status=status)

        def _check_host(self) -> bool:
            allowed_hosts, _ = _allowed_hosts_and_origins(self.server.server_address)
            hosts = self.headers.get_all("Host") or []
            if len(hosts) != 1 or hosts[0].strip().lower() not in allowed_hosts:
                self._send_json({"error": "Forbidden host header."}, status=HTTPStatus.FORBIDDEN)
                return False
            return True

        def _check_origin(self) -> bool:
            _, allowed_origins = _allowed_hosts_and_origins(self.server.server_address)
            fetch_sites = self.headers.get_all("Sec-Fetch-Site") or []
            if len(fetch_sites) > 1 or (
                len(fetch_sites) == 1 and fetch_sites[0].strip().lower() not in ("same-origin", "none")
            ):
                self._send_json({"error": "Cross-site request blocked."}, status=HTTPStatus.FORBIDDEN)
                return False
            origins = self.headers.get_all("Origin") or []
            if len(origins) > 1 or (len(origins) == 1 and origins[0].strip().lower() not in allowed_origins):
                self._send_json({"error": "Forbidden request origin."}, status=HTTPStatus.FORBIDDEN)
                return False
            return True

        def _has_cookie_token(self, name: str, expected: str) -> bool:
            for raw_cookie in self.headers.get_all("Cookie") or []:
                jar = SimpleCookie()
                try:
                    jar.load(raw_cookie)
                except CookieError:
                    continue
                morsel = jar.get(name)
                if morsel is not None and hmac.compare_digest(morsel.value, expected):
                    return True
            return False

        def _check_token(self, *, allow_sse_cookie: bool = False) -> bool:
            hdr = self.headers.get("X-Antenna-Token")
            if isinstance(hdr, str) and hmac.compare_digest(hdr, state.api_token):
                return True
            if allow_sse_cookie and self._has_cookie_token("antenna_sse", state.sse_token):
                return True
            self._send_json({"error": "Missing or invalid session token."}, status=HTTPStatus.FORBIDDEN)
            return False

        def _check_api_access(self, *, allow_sse_cookie: bool = False) -> bool:
            return self._check_origin() and self._check_token(allow_sse_cookie=allow_sse_cookie)

        def _read_json_body(self, max_bytes: int = MAX_BODY_BYTES) -> Any | None:
            ct_headers = self.headers.get_all("Content-Type") or []
            if len(ct_headers) != 1 or self.headers.get_content_type() != "application/json":
                self._send_json(
                    {"error": "Content-Type must be application/json."},
                    status=HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                )
                return None
            length_headers = self.headers.get_all("Content-Length") or []
            if len(length_headers) != 1:
                self._send_json({"error": "Missing or duplicate Content-Length."}, status=HTTPStatus.BAD_REQUEST)
                return None
            try:
                length = int(length_headers[0])
            except ValueError:
                self._send_json({"error": "Invalid Content-Length."}, status=HTTPStatus.BAD_REQUEST)
                return None
            if length <= 0:
                self._send_json({"error": "Request body must not be empty."}, status=HTTPStatus.BAD_REQUEST)
                return None
            if length > max_bytes:
                self._send_json(
                    {"error": f"Request body exceeds maximum of {max_bytes} bytes."},
                    status=HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                )
                return None
            try:
                raw_bytes = self.rfile.read(length)
            except (TimeoutError, OSError):
                return None
            if len(raw_bytes) != length:
                self._send_json({"error": "Incomplete request body."}, status=HTTPStatus.BAD_REQUEST)
                return None
            try:
                return loads_strict_json(raw_bytes.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError):
                self._send_json({"error": "Malformed JSON payload."}, status=HTTPStatus.BAD_REQUEST)
                return None

        def do_GET(self) -> None:  # noqa: N802
            if not self._check_host():
                return
            parsed = urlparse(self.path)
            path = parsed.path
            query = parse_qs(parsed.query)

            if path in ("/", "/dashboard.html"):
                if not self._has_cookie_token("antenna_session", state.session_token):
                    self._send_bytes(
                        _render_unlock_page(),
                        "text/html; charset=utf-8",
                        status=HTTPStatus.UNAUTHORIZED,
                        csp=_AUTH_CSP,
                    )
                    return
                nonce = secrets.token_urlsafe(18)
                csp = (
                    f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'unsafe-inline'; "
                    "connect-src 'self'; img-src 'none'; object-src 'none'; base-uri 'none'; "
                    "form-action 'none'; frame-ancestors 'none'"
                )
                cookie = f"antenna_sse={state.sse_token}; HttpOnly; SameSite=Strict; Path=/events"
                try:
                    html_bytes = state.get_html_bytes(script_nonce=nonce)
                except AntennaDesignerError as exc:
                    self._send_error_exc(exc)
                    return
                self._send_bytes(
                    html_bytes,
                    "text/html; charset=utf-8",
                    csp=csp,
                    extra_headers=[("Set-Cookie", cookie)],
                )
                return
            if path == "/health":
                self._send_json({"status": "ok", "version": __version__})
                return
            if path == "/api/catalog":
                if not self._check_api_access():
                    return
                self._send_bytes(state._catalog_bytes, "application/json; charset=utf-8")
                return
            if path == "/api/designs":
                if not self._check_api_access():
                    return
                try:
                    designs = state.get_all_designs()
                    with state._lock:
                        active_id = state.active_design_id
                    self._send_json({"designs": designs, "active_design_id": active_id})
                except AntennaDesignerError as exc:
                    self._send_error_exc(exc)
                return
            if path == "/api/designs/export":
                if not self._check_api_access():
                    return
                try:
                    if "id" in query and query["id"]:
                        with state._store_lock:
                            rec = get_design(query["id"][0], state.catalog, designs_dir=state.designs_dir)
                        self._send_json(strip_runtime_fields(rec), download_name=f"{rec['id']}.json")
                        return
                    records = state.get_all_designs()
                    include_pre = query.get("include_predefined", ["0"])[0] in ("1", "true", "yes")
                    selected = records if include_pre else [r for r in records if not r["readonly"]]
                    self._send_json(build_bundle_export(selected), download_name="antenna-designs-bundle.json")
                except AntennaDesignerError as exc:
                    self._send_error_exc(exc)
                return
            if path == "/events":
                if not self._check_api_access(allow_sse_cookie=True):
                    return
                sub = state.subscribe()
                if sub is None:
                    self._send_json(
                        {"error": "Too many active event streams."},
                        status=HTTPStatus.SERVICE_UNAVAILABLE,
                    )
                    return
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "keep-alive")
                self._send_security_headers()
                self.end_headers()
                idle_ticks = 0
                try:
                    self.wfile.write(b": connected\n\n")
                    self.wfile.flush()
                    while not sub.closed.is_set():
                        try:
                            ev_name, data = sub.events.get(timeout=SSE_POLL_INTERVAL_S)
                        except queue.Empty:
                            idle_ticks += 1
                            if idle_ticks >= SSE_HEARTBEAT_TICKS and not sub.closed.is_set():
                                idle_ticks = 0
                                self.wfile.write(b": heartbeat\n\n")
                                self.wfile.flush()
                            continue
                        if sub.closed.is_set():
                            break
                        idle_ticks = 0
                        self.wfile.write(f"event: {ev_name}\ndata: {data}\n\n".encode("utf-8"))
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
                    pass
                finally:
                    state.unsubscribe(sub)
                return
            self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)

        def _handle_auth_post(self) -> None:
            if not self._check_origin():
                return
            ct_headers = self.headers.get_all("Content-Type") or []
            if len(ct_headers) != 1 or self.headers.get_content_type() != "application/x-www-form-urlencoded":
                self._send_json(
                    {"error": "Content-Type must be application/x-www-form-urlencoded."},
                    status=HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                )
                return
            length_headers = self.headers.get_all("Content-Length") or []
            if len(length_headers) != 1:
                self._send_json({"error": "Missing or duplicate Content-Length."}, status=HTTPStatus.BAD_REQUEST)
                return
            try:
                length = int(length_headers[0])
            except ValueError:
                self._send_json({"error": "Invalid Content-Length."}, status=HTTPStatus.BAD_REQUEST)
                return
            if length <= 0 or length > MAX_AUTH_BODY_BYTES:
                self._send_json({"error": "Invalid authentication payload size."}, status=HTTPStatus.BAD_REQUEST)
                return
            try:
                raw_bytes = self.rfile.read(length)
            except (TimeoutError, OSError):
                return
            if len(raw_bytes) != length:
                self._send_json({"error": "Incomplete request body."}, status=HTTPStatus.BAD_REQUEST)
                return
            try:
                form = parse_qs(raw_bytes.decode("utf-8"), keep_blank_values=False)
            except UnicodeDecodeError:
                self._send_json({"error": "Malformed form payload."}, status=HTTPStatus.BAD_REQUEST)
                return
            vals = form.get("token") or []
            if len(vals) != 1 or not state.consume_bootstrap_token(vals[0]):
                self._send_bytes(
                    _render_unlock_page("Invalid, used, or expired bootstrap token."),
                    "text/html; charset=utf-8",
                    status=HTTPStatus.FORBIDDEN,
                    csp=_AUTH_CSP,
                )
                return
            session_cookie = f"antenna_session={state.session_token}; HttpOnly; SameSite=Strict; Path=/"
            self._send_bytes(
                b"",
                "text/plain; charset=utf-8",
                status=HTTPStatus.SEE_OTHER,
                extra_headers=[("Location", "/"), ("Set-Cookie", session_cookie)],
            )

        def do_POST(self) -> None:  # noqa: N802
            if not self._check_host():
                return
            parsed = urlparse(self.path)
            path = parsed.path
            if path == "/auth":
                self._handle_auth_post()
                return
            if not self._check_api_access():
                return
            query = parse_qs(parsed.query)

            if path == "/api/simulate":
                raw_obj = self._read_json_body(MAX_BODY_BYTES)
                if raw_obj is None:
                    return
                if not isinstance(raw_obj, dict):
                    self._send_json({"error": "Simulation payload must be a JSON object."}, status=HTTPStatus.BAD_REQUEST)
                    return
                try:
                    state.update(raw_obj)
                    with state._lock:
                        if state._views_invalidated:
                            raise DataFormatError("Dashboard view state is unavailable.")
                        body = state._payload_bytes
                except AntennaDesignerError as exc:
                    self._send_error_exc(exc)
                    return
                self._send_bytes(body, "application/json; charset=utf-8")
                return

            if path == "/api/height-sweep":
                raw_obj = self._read_json_body(MAX_BODY_BYTES)
                if raw_obj is None:
                    return
                if not isinstance(raw_obj, dict):
                    self._send_json({"error": "Height sweep payload must be a JSON object."}, status=HTTPStatus.BAD_REQUEST)
                    return
                try:
                    hs = state.height_sweep_for(raw_obj)
                except AntennaDesignerError as exc:
                    self._send_error_exc(exc)
                    return
                self._send_json({"height_sweep": hs}, status=HTTPStatus.OK)
                return

            if path == "/api/designs":
                raw_obj = self._read_json_body(MAX_BODY_BYTES)
                if raw_obj is None:
                    return
                if not isinstance(raw_obj, dict):
                    self._send_json({"error": "Design payload must be a JSON object."}, status=HTTPStatus.BAD_REQUEST)
                    return
                sim_flag = query.get("simulate", ["1"])[0] in ("1", "true", "yes")
                try:
                    result = state.save_design(raw_obj, overwrite=False, simulate=sim_flag, reset_created_utc=True)
                except AntennaDesignerError as exc:
                    self._send_error_exc(exc)
                    return
                self._send_json(result, status=HTTPStatus.CREATED)
                return

            if path == "/api/designs/import":
                raw_obj = self._read_json_body(MAX_IMPORT_BODY_BYTES)
                if raw_obj is None:
                    return
                conflict = query.get("conflict", ["rename"])[0]
                try:
                    result = state.import_bundle(raw_obj, conflict=conflict)
                except AntennaDesignerError as exc:
                    self._send_error_exc(exc)
                    return
                self._send_json(result, status=HTTPStatus.OK)
                return

            self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)

        def do_PUT(self) -> None:  # noqa: N802
            if not self._check_host() or not self._check_api_access():
                return
            parsed = urlparse(self.path)
            path = parsed.path
            query = parse_qs(parsed.query)
            if not path.startswith("/api/designs/"):
                self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)
                return
            design_id = unquote(path[len("/api/designs/") :])
            if "/" in design_id or not design_id:
                self._send_json({"error": "Invalid design ID in URL."}, status=HTTPStatus.BAD_REQUEST)
                return
            raw_obj = self._read_json_body(MAX_BODY_BYTES)
            if raw_obj is None:
                return
            if not isinstance(raw_obj, dict):
                self._send_json({"error": "Design payload must be a JSON object."}, status=HTTPStatus.BAD_REQUEST)
                return
            sim_flag = query.get("simulate", ["1"])[0] in ("1", "true", "yes")
            try:
                result = state.update_design(design_id, raw_obj, simulate=sim_flag)
            except AntennaDesignerError as exc:
                self._send_error_exc(exc)
                return
            self._send_json(result, status=HTTPStatus.OK)

        def do_DELETE(self) -> None:  # noqa: N802
            if not self._check_host() or not self._check_api_access():
                return
            parsed = urlparse(self.path)
            path = parsed.path
            if not path.startswith("/api/designs/"):
                self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)
                return
            design_id = unquote(path[len("/api/designs/") :])
            if "/" in design_id or not design_id:
                self._send_json({"error": "Invalid design ID in URL."}, status=HTTPStatus.BAD_REQUEST)
                return
            try:
                result = state.delete_design(design_id)
            except AntennaDesignerError as exc:
                self._send_error_exc(exc)
                return
            self._send_json(result, status=HTTPStatus.OK)

    return Handler


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Serve live Antenna Designer dashboard with SSE updates and JSON design CRUD.")
    parser.add_argument("--host", default="127.0.0.1", help="Loopback bind address (127.0.0.1, ::1, or localhost; default: 127.0.0.1).")
    parser.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765).")
    parser.add_argument("--config", type=Path, help="Optional initial JSON configuration or design file.")
    parser.add_argument("--design", dest="design_id", help="Optional initial saved design ID.")
    parser.add_argument("--designs-dir", type=Path, help="Override directory for custom design JSON files (default: designs/).")
    parser.add_argument("--token-file", type=Path, help="Write the single-use bootstrap token to this 0600 file instead of stdout (required when stdout is not a TTY).")
    parser.add_argument("--no-bundle-library", action="store_true", help="Disable the in-memory per-configuration simulation cache.")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    token_file_written: Path | None = None
    try:
        host = validate_loopback_host(args.host)
        if args.token_file is None and not sys.stdout.isatty():
            raise ValidationError(
                "Refusing to print bootstrap token to non-interactive stdout; run in a terminal or pass --token-file <path>."
            )
        initial: dict[str, Any] | None = None
        if args.config is not None:
            loaded = load_json_file(args.config)
            if not isinstance(loaded, dict):
                raise ValidationError("Initial configuration JSON must be an object.")
            if loaded.get("kind") == KIND_DESIGN:
                cfg = loaded.get("config")
                if not isinstance(cfg, dict):
                    raise ValidationError("Initial design JSON field 'config' must be an object.")
                initial = dict(cfg)
            else:
                initial = loaded
        state = DashboardState(
            initial,
            initial_design_id=args.design_id,
            designs_dir=args.designs_dir,
            bundle_library=not args.no_bundle_library,
        )
        token = state.bootstrap_token
        if token is None:
            raise ValidationError("Failed to initialize bootstrap token.")
        server = BoundedThreadingHTTPServer((host, args.port), make_handler(state))
        if args.token_file is not None:
            try:
                write_text_file(args.token_file, f"{token}\n")
            except AntennaDesignerError:
                server.server_close()
                raise
            token_file_written = args.token_file
    except AntennaDesignerError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return exc.exit_code

    url_host = f"[{host}]" if ":" in host else host
    print(f"Serving Antenna Designer dashboard at http://{url_host}:{server.server_address[1]}/ (Ctrl+C to stop)")
    if token_file_written is not None:
        print(f"Session bootstrap token written (0600, single-use) to: {token_file_written}")
    else:
        print(f"Session bootstrap token (single-use, expires in 10 min, enter at unlock prompt): {token}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")
    finally:
        server.server_close()
        if token_file_written is not None:
            try:
                token_file_written.unlink(missing_ok=True)
            except OSError:
                pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
