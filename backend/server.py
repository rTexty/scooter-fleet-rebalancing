#!/usr/bin/env python3
"""HTTP service for the Switchyard live simulation.

The service uses the Python standard library, serves assets from frontend/, and
binds to loopback by default. Railway terminates HTTPS for the public demo.
The service exposes the /api/ contract from docs/contracts.md. Live snapshots are
produced by backend.simulation; this module never fabricates simulation data.
"""

from __future__ import annotations

import copy
import errno
import ipaddress
import json
import mimetypes
import os
import re
import sys
import threading
import traceback
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Mapping
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.catalog import (
    MAX_ID_LENGTH, PERIODS, StartupError, _integral_value, _is_finite_number,
    _loads_strict_json, _nonempty_string, choose_default_scenario, load_scenarios, prepare_case, resize_geographic_fleet,
)

ALGORITHMS = ["greedy", "hill", "anneal"]
DEFAULT_PORT = 8765
DEFAULT_FRONTEND_DIR = ROOT / "frontend"
DEFAULT_SCENARIO_DIR = DEFAULT_FRONTEND_DIR / "map-demo" / "scenarios"

MAX_BODY_BYTES = 64 * 1024
MAX_STEP_MINUTES = 600.0
MAX_TRAFFIC_FACTOR = 10.0
MAX_EDGE_IDS = 256
MAX_SEED = 2**31 - 1
MAX_BENCHMARK_SCENARIOS = 32
MAX_BENCHMARK_SEEDS = 16
MAX_BENCHMARK_RUNS = 120

JSON_CONTENT_TYPE = "application/json; charset=utf-8"
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-origin",
}
STATIC_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; connect-src 'self'; font-src 'self'; "
    "object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
)


class ApiError(Exception):
    """An HTTP-visible error with a JSON error payload."""

    def __init__(self, status: int, message: str, headers: Mapping[str, str] | None = None):
        super().__init__(message)
        self.status = int(status)
        self.message = message
        self.headers = dict(headers or {})


def parse_port(value: str | None) -> int:
    """Parse the public PORT setting, using the documented default."""
    if value is None or value == "":
        return DEFAULT_PORT
    try:
        port = int(value, 10)
    except (TypeError, ValueError) as exc:
        raise StartupError(
            f"PORT must be an integer between 1 and 65535; got {value!r}. "
            "Unset PORT or set it to an available port such as 8765."
        ) from exc
    if not 1 <= port <= 65535:
        raise StartupError(
            f"PORT must be an integer between 1 and 65535; got {port}. "
            "Set PORT to an available port such as 8765."
        )
    return port


def load_integrations() -> tuple[Callable[..., Any], Callable[..., dict]]:
    """Import the peer-owned runtime boundaries required for production use."""
    try:
        from backend.simulation import Simulation  # type: ignore[import-not-found]
    except Exception as exc:
        raise StartupError(
            "Cannot start Switchyard: integrated backend/simulation.py is unavailable "
            f"or failed to import ({type(exc).__name__}: {exc}). Integrate or repair "
            "the simulation worker output; the HTTP service never substitutes fixture "
            "or synthetic simulation data."
        ) from exc
    try:
        from benchmarks.runner import run_case  # type: ignore[import-not-found]
    except Exception as exc:
        raise StartupError(
            "Cannot start Switchyard: integrated benchmarks/runner.py is unavailable "
            f"or failed to import ({type(exc).__name__}: {exc}). Integrate or repair "
            "the benchmark worker output before serving the frozen benchmark API."
        ) from exc
    return partial(Simulation, balance_workload=True), run_case


class SwitchyardService:
    """Thread-safe owner of the single live simulation and benchmark runner."""

    def __init__(
        self,
        scenario_dir: str | Path,
        simulation_factory: Callable[..., Any],
        benchmark_runner: Callable[..., dict],
        autostart: bool = True,
    ):
        self.scenarios = load_scenarios(scenario_dir)
        self.default_algorithm = "hill"
        self.default_scenario = choose_default_scenario(self.scenarios)
        self.simulation_factory = simulation_factory
        self.benchmark_runner = benchmark_runner
        self._lock = threading.RLock()
        self._benchmark_lock = threading.Lock()
        self._simulation = None
        self._current_case: dict[str, Any] | None = None
        if autostart:
            try:
                self.reset(self.default_scenario, self.default_algorithm, seed=None, period=None)
            except Exception as exc:
                if isinstance(exc, StartupError):
                    raise
                raise StartupError(
                    f"Default scenario {self.default_scenario!r} could not be started by "
                    f"backend.simulation ({type(exc).__name__}: {exc}). Integrate a "
                    "compatible simulation and validate the scenario before starting."
                ) from exc

    def catalog(self) -> dict[str, Any]:
        entries = []
        for scenario_id in sorted(self.scenarios):
            case = self.scenarios[scenario_id]
            entries.append(
                {
                    "id": scenario_id,
                    "title": case.get("title") if isinstance(case.get("title"), str) else scenario_id,
                    "difficulty": case["difficulty"],
                    "fleet_size": len(case["trucks"]),
                    "period": case["period"],
                }
            )
        return {
            "scenarios": entries,
            "algorithms": list(ALGORITHMS),
            "default_algorithm": self.default_algorithm,
            "default_scenario": self.default_scenario,
        }

    def _require_simulation(self):
        if self._simulation is None:
            raise ApiError(404, "no simulation has been initialized")
        return self._simulation

    @staticmethod
    def _copy_payload(value: Any) -> Any:
        return copy.deepcopy(value)

    def state(self) -> dict[str, Any]:
        with self._lock:
            simulation = self._require_simulation()
            return self._copy_payload(simulation.snapshot())

    def reset(
        self,
        scenario_id: str,
        algorithm: str,
        seed: int | None = None,
        period: str | None = None,
        fleet_size: int | None = None,
    ) -> dict[str, Any]:
        source = self.scenarios.get(scenario_id)
        if source is None:
            raise ApiError(404, f"unknown scenario id {scenario_id!r}")
        prepared = prepare_case(source, period)
        if fleet_size is not None:
            try:
                prepared = resize_geographic_fleet(prepared, fleet_size)
            except ValueError as exc:
                raise ApiError(400, str(exc)) from exc
        if seed is None:
            seed = _integral_value(prepared.get("seed", 0))
            if seed is None or seed < 0:
                raise ApiError(400, f"scenario {scenario_id!r} has an invalid default seed")

        with self._lock:
            try:
                simulation = self.simulation_factory(prepared, algorithm=algorithm, seed=seed)
                snapshot = simulation.snapshot()
            except ValueError as exc:
                raise ApiError(400, f"scenario rejected by simulation: {exc}") from exc
            self._simulation = simulation
            self._current_case = copy.deepcopy(prepared)
            return self._copy_payload(snapshot)

    def step(self, minutes: float) -> dict[str, Any]:
        with self._lock:
            simulation = self._require_simulation()
            try:
                return self._copy_payload(simulation.step(minutes))
            except ValueError as exc:
                raise ApiError(400, str(exc) or "simulation rejected the step") from exc

    def event(self, kind: str, edge_ids: list[str], factor: float) -> dict[str, Any]:
        with self._lock:
            simulation = self._require_simulation()
            current = self._current_case or {}
            known_edges = {
                edge.get("id")
                for edge in current.get("edges", [])
                if isinstance(edge, dict) and isinstance(edge.get("id"), str)
            }
            unknown = [edge_id for edge_id in edge_ids if edge_id not in known_edges]
            if unknown:
                raise ApiError(400, "unknown edge id(s) for the current scenario: " + ", ".join(unknown))
            try:
                return self._copy_payload(simulation.event(kind, list(edge_ids), factor=factor))
            except ValueError as exc:
                raise ApiError(400, str(exc) or "simulation rejected the road event") from exc

    def benchmark(
        self,
        scenario_ids: list[str],
        algorithms: list[str],
        seeds: list[int],
    ) -> dict[str, list[dict[str, Any]]]:
        missing = [scenario_id for scenario_id in scenario_ids if scenario_id not in self.scenarios]
        if missing:
            raise ApiError(404, "unknown scenario id(s): " + ", ".join(missing))

        results = []
        with self._benchmark_lock:
            for scenario_id in scenario_ids:
                for algorithm in algorithms:
                    for seed in seeds:
                        # Every trial receives a fresh deep copy. Neither the live
                        # simulation nor the immutable catalog is shared with it.
                        trial_case = copy.deepcopy(self.scenarios[scenario_id])
                        try:
                            result = self.benchmark_runner(
                                trial_case,
                                algorithm=algorithm,
                                seed=seed,
                            )
                        except ValueError as exc:
                            raise ApiError(400, f"benchmark rejected the input: {exc}") from exc
                        if not isinstance(result, dict):
                            raise TypeError("benchmark runner must return a JSON-compatible object")
                        results.append(copy.deepcopy(result))
        return {"results": results}


def _validate_keys(body: Mapping[str, Any], required: set[str], optional: set[str]) -> None:
    missing = sorted(required - set(body))
    if missing:
        raise ApiError(400, "missing required field(s): " + ", ".join(missing))
    unknown = sorted(set(body) - required - optional)
    if unknown:
        raise ApiError(400, "unknown field(s): " + ", ".join(unknown))


def _validate_identifier(value: Any, field: str) -> str:
    if not _nonempty_string(value):
        raise ApiError(400, f"{field} must be a nonempty string of at most {MAX_ID_LENGTH} characters")
    return value


def _validate_seed(value: Any, field: str = "seed") -> int:
    seed = _integral_value(value)
    if seed is None or seed < 0 or seed > MAX_SEED:
        raise ApiError(400, f"{field} must be an integer between 0 and {MAX_SEED}")
    return seed


def validate_reset_body(body: Mapping[str, Any]) -> tuple[str, str, int | None, str | None, int | None]:
    _validate_keys(body, {"scenario_id", "algorithm"}, {"seed", "period", "fleet_size"})
    scenario_id = _validate_identifier(body["scenario_id"], "scenario_id")
    algorithm = _validate_identifier(body["algorithm"], "algorithm")
    if algorithm not in ALGORITHMS:
        raise ApiError(400, "algorithm must be one of: " + ", ".join(ALGORITHMS))
    seed = _validate_seed(body["seed"]) if "seed" in body else None
    period = None
    if "period" in body:
        period = _validate_identifier(body["period"], "period")
        if period not in PERIODS:
            raise ApiError(400, "period must be one of: " + ", ".join(PERIODS))
    fleet_size = body.get("fleet_size")
    if "fleet_size" in body and (type(fleet_size) is not int or not 2 <= fleet_size <= 12):
        raise ApiError(400, "Fleet size must be a whole number from 2 to 12")
    return scenario_id, algorithm, seed, period, fleet_size


def validate_step_body(body: Mapping[str, Any]) -> float:
    _validate_keys(body, {"minutes"}, set())
    minutes = body["minutes"]
    if not _is_finite_number(minutes) or minutes <= 0 or minutes > MAX_STEP_MINUTES:
        raise ApiError(400, f"minutes must be a finite number greater than 0 and at most {MAX_STEP_MINUTES:g}")
    return float(minutes)


def validate_event_body(body: Mapping[str, Any]) -> tuple[str, list[str], float]:
    _validate_keys(body, {"kind", "edge_ids"}, {"factor"})
    kind = _validate_identifier(body["kind"], "kind")
    if kind not in {"close", "open", "traffic"}:
        raise ApiError(400, "kind must be close, open, or traffic")
    raw_edge_ids = body["edge_ids"]
    if not isinstance(raw_edge_ids, list) or not raw_edge_ids or len(raw_edge_ids) > MAX_EDGE_IDS:
        raise ApiError(400, f"edge_ids must be a nonempty list of at most {MAX_EDGE_IDS} edge ids")
    edge_ids = [_validate_identifier(value, "edge_ids[]") for value in raw_edge_ids]
    if len(set(edge_ids)) != len(edge_ids):
        raise ApiError(400, "edge_ids must not contain duplicates")
    factor = body.get("factor", 1.0)
    if not _is_finite_number(factor) or factor <= 0 or factor > MAX_TRAFFIC_FACTOR:
        raise ApiError(400, f"factor must be a finite number greater than 0 and at most {MAX_TRAFFIC_FACTOR:g}")
    return kind, edge_ids, float(factor)


def _validate_string_list(value: Any, field: str, maximum: int) -> list[str]:
    if not isinstance(value, list) or not value or len(value) > maximum:
        raise ApiError(400, f"{field} must be a nonempty list of at most {maximum} entries")
    return [_validate_identifier(item, f"{field}[]") for item in value]


def validate_benchmark_body(body: Mapping[str, Any]) -> tuple[list[str], list[str], list[int]]:
    _validate_keys(body, {"scenario_ids", "algorithms"}, {"seeds"})
    scenario_ids = _validate_string_list(body["scenario_ids"], "scenario_ids", MAX_BENCHMARK_SCENARIOS)
    algorithms = _validate_string_list(body["algorithms"], "algorithms", len(ALGORITHMS))
    invalid_algorithms = [algorithm for algorithm in algorithms if algorithm not in ALGORITHMS]
    if invalid_algorithms:
        raise ApiError(400, "unknown algorithm(s): " + ", ".join(invalid_algorithms))

    raw_seeds = body.get("seeds", [0])
    if not isinstance(raw_seeds, list) or not raw_seeds or len(raw_seeds) > MAX_BENCHMARK_SEEDS:
        raise ApiError(400, f"seeds must be a nonempty list of at most {MAX_BENCHMARK_SEEDS} integers")
    seeds = [_validate_seed(value, "seeds[]") for value in raw_seeds]
    runs = len(scenario_ids) * len(algorithms) * len(seeds)
    if runs > MAX_BENCHMARK_RUNS:
        raise ApiError(400, f"benchmark requests at most {MAX_BENCHMARK_RUNS} combined runs")
    return scenario_ids, algorithms, seeds


def _authority_parts(authority: str) -> tuple[str, int | None] | None:
    if not authority or any(character.isspace() for character in authority):
        return None
    if "@" in authority or "/" in authority:
        return None
    host: str
    port: int | None = None
    if authority.startswith("["):
        closing = authority.find("]")
        if closing < 0:
            return None
        host = authority[1:closing]
        rest = authority[closing + 1:]
        if rest:
            if not rest.startswith(":") or not rest[1:].isdigit():
                return None
            port = int(rest[1:])
    elif authority.count(":") == 1:
        host, port_text = authority.rsplit(":", 1)
        if not port_text.isdigit():
            return None
        port = int(port_text)
    elif ":" in authority:
        return None
    else:
        host = authority
    if not host or port is not None and not 0 < port <= 65535:
        return None
    return host.lower(), port


def _normalized_authority(authority: str) -> tuple[str, int] | None:
    parts = _authority_parts(authority)
    if parts is None:
        return None
    host, port = parts
    return host, 80 if port is None else port


def _is_loopback_host(hostname: str) -> bool:
    normalized = hostname.rstrip(".").lower()
    if normalized == "localhost" or normalized.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(normalized).is_loopback
    except ValueError:
        return False


def validate_frontend(frontend_dir: str | Path, entry_document: str = "index.html") -> Path:
    root = Path(frontend_dir)
    if not root.is_dir():
        raise StartupError(
            f"Frontend directory '{root}' is missing. Integrate the frontend/ assets; "
            "the server does not expose substitute files or directories outside frontend/."
        )
    index = root / entry_document
    if not index.is_file():
        raise StartupError(
            f"Frontend directory '{root}' has no {entry_document}. Integrate the complete "
            "frontend/ assets before starting."
        )
    return root.resolve()


class SwitchyardHTTPServer(ThreadingHTTPServer):
    """Threading HTTP server carrying service state without global mutation."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        handler_class: type[BaseHTTPRequestHandler],
        service: SwitchyardService,
        frontend_root: Path,
        entry_document: str,
        public_domain: str | None = None,
    ):
        self.service = service
        self.frontend_root = frontend_root
        self.entry_document = entry_document
        self.public_domain = public_domain
        super().__init__(server_address, handler_class)


class SwitchyardHandler(BaseHTTPRequestHandler):
    server_version = "Switchyard/1.0"
    protocol_version = "HTTP/1.1"

    @property
    def service(self) -> SwitchyardService:
        return self.server.service  # type: ignore[attr-defined]

    @property
    def frontend_root(self) -> Path:
        return self.server.frontend_root  # type: ignore[attr-defined]

    def log_message(self, format: str, *args: Any) -> None:
        # The demo is a local single-user process. Access logging is opt-in to
        # keep startup and defense output clean.
        if os.environ.get("SWITCHYARD_ACCESS_LOG"):
            super().log_message(format, *args)

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_HEAD(self) -> None:
        self._dispatch("HEAD")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def do_PUT(self) -> None:
        self._method_not_allowed("PUT")

    def do_PATCH(self) -> None:
        self._method_not_allowed("PATCH")

    def do_DELETE(self) -> None:
        self._method_not_allowed("DELETE")

    def do_OPTIONS(self) -> None:
        self._method_not_allowed("OPTIONS")

    def do_TRACE(self) -> None:
        self._method_not_allowed("TRACE")

    def do_CONNECT(self) -> None:
        self._method_not_allowed("CONNECT")

    def _method_not_allowed(self, method: str) -> None:
        self._send_json(
            {"error": f"method {method} is not allowed"},
            status=405,
            headers={"Allow": "GET, HEAD, POST"},
        )

    def _dispatch(self, method: str) -> None:
        try:
            parsed = urlsplit(self.path)
            path = parsed.path
            if method in {"GET", "HEAD"}:
                self._handle_read(method, path)
            elif method == "POST":
                self._handle_write(path)
            else:  # pragma: no cover - defensive; methods are routed explicitly
                raise ApiError(405, f"method {method} is not allowed", {"Allow": "GET, HEAD, POST"})
        except ApiError as exc:
            self._send_json({"error": exc.message}, status=exc.status, headers=exc.headers)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            traceback.print_exc()
            self._send_json({"error": "internal server error"}, status=500)

    def _handle_read(self, method: str, path: str) -> None:
        head_only = method == "HEAD"
        if path == "/health":
            self._send_json({"status": "ok"}, head_only=head_only)
            return
        if path == "/api/scenarios":
            self._send_json(self.service.catalog(), head_only=head_only)
            return
        if path == "/api/state":
            self._send_json(self.service.state(), head_only=head_only)
            return
        if path.startswith("/api/"):
            if path in {"/api/reset", "/api/step", "/api/event", "/api/benchmark"}:
                raise ApiError(405, "method is not allowed for this API endpoint", {"Allow": "POST"})
            raise ApiError(404, "API endpoint not found")
        self._serve_static(path, head_only=head_only)

    def _handle_write(self, path: str) -> None:
        if not path.startswith("/api/"):
            raise ApiError(405, "writes are only allowed on frozen API endpoints", {"Allow": "GET, HEAD"})
        if path not in {"/api/reset", "/api/step", "/api/event", "/api/benchmark"}:
            if path in {"/api/scenarios", "/api/state", "/health"}:
                raise ApiError(405, "method is not allowed for this API endpoint", {"Allow": "GET, HEAD"})
            raise ApiError(404, "API endpoint not found")

        self._require_same_origin_write()
        body = self._read_json_body()
        if path == "/api/reset":
            scenario_id, algorithm, seed, period, fleet_size = validate_reset_body(body)
            payload = self.service.reset(scenario_id, algorithm, seed=seed, period=period, fleet_size=fleet_size)
        elif path == "/api/step":
            payload = self.service.step(validate_step_body(body))
        elif path == "/api/event":
            kind, edge_ids, factor = validate_event_body(body)
            payload = self.service.event(kind, edge_ids, factor)
        else:
            scenario_ids, algorithms, seeds = validate_benchmark_body(body)
            payload = self.service.benchmark(scenario_ids, algorithms, seeds)
        self._send_json(payload)

    def _send_json(
        self,
        payload: Any,
        status: int = 200,
        head_only: bool = False,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        encoded = json.dumps(
            payload,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        ).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", JSON_CONTENT_TYPE)
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        for name, value in SECURITY_HEADERS.items():
            self.send_header(name, value)
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        if not head_only:
            try:
                self.wfile.write(encoded)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def _read_json_body(self) -> dict[str, Any]:
        transfer_encoding = self.headers.get("Transfer-Encoding")
        if transfer_encoding and transfer_encoding.lower() not in {"identity"}:
            raise ApiError(400, "chunked or encoded request bodies are not supported")
        content_type = self.headers.get("Content-Type")
        media_type = content_type.split(";", 1)[0].strip().lower() if content_type else ""
        if media_type != "application/json":
            raise ApiError(400, "request body must use Content-Type application/json")
        length_headers = self.headers.get_all("Content-Length", [])
        if len(length_headers) != 1:
            raise ApiError(400, "exactly one Content-Length header is required")
        length_text = length_headers[0].strip()
        if not length_text.isdigit():
            raise ApiError(400, "Content-Length must be a nonnegative integer")
        length = int(length_text, 10)
        if length < 0:
            raise ApiError(400, "Content-Length must not be negative")
        if length > MAX_BODY_BYTES:
            raise ApiError(413, f"request body exceeds the {MAX_BODY_BYTES}-byte limit")
        raw = self.rfile.read(length)
        if len(raw) != length:
            raise ApiError(400, "request body ended before Content-Length bytes were received")
        try:
            text = raw.decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise ApiError(400, "request body must be valid UTF-8") from exc
        try:
            payload = _loads_strict_json(text)
        except ValueError as exc:
            raise ApiError(400, f"request body must be valid JSON: {exc}") from exc
        if not isinstance(payload, dict):
            raise ApiError(400, "request body must be a JSON object")
        return payload

    def _require_same_origin_write(self) -> None:
        fetch_site = self.headers.get("Sec-Fetch-Site")
        if fetch_site and fetch_site.lower() == "cross-site":
            raise ApiError(403, "cross-site writes are not allowed")

        host = self.headers.get("Host")
        origin = self.headers.get("Origin")
        public_domain = self.server.public_domain
        if public_domain is not None:
            # Railway forwards the original host after terminating HTTPS.
            public_host = self.headers.get("X-Forwarded-Host", host or "").lower()
            if (
                public_host not in {public_domain, f"{public_domain}:443"}
                or origin != f"https://{public_domain}"
            ):
                raise ApiError(403, "writes require the configured HTTPS origin")
            return

        if host is None:
            raise ApiError(403, "same-origin writes require a Host header")
        host_authority = _normalized_authority(host)
        if host_authority is None or not _is_loopback_host(host_authority[0]):
            raise ApiError(403, "writes are only accepted for the loopback service")

        if origin is None:
            return
        try:
            parsed_origin = urlsplit(origin)
        except ValueError as exc:
            raise ApiError(403, "invalid Origin header") from exc
        if (
            parsed_origin.scheme.lower() != "http"
            or parsed_origin.path not in {"", "/"}
            or parsed_origin.query
            or parsed_origin.fragment
        ):
            raise ApiError(403, "invalid Origin header")
        origin_authority = _normalized_authority(parsed_origin.netloc)
        if origin_authority is None or origin_authority != host_authority:
            raise ApiError(403, "cross-origin writes are not allowed")

    def _resolve_static(self, raw_path: str) -> Path:
        try:
            decoded = unquote(raw_path, encoding="utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise ApiError(404, "static resource not found") from exc
        if (
            not decoded.startswith("/")
            or "\\" in decoded
            or any(ord(character) < 32 or ord(character) == 127 for character in decoded)
        ):
            raise ApiError(404, "static resource not found")

        parts: list[str] = []
        for part in decoded.lstrip("/").split("/"):
            if part in {"", "."}:
                continue
            if part == "..":
                raise ApiError(404, "static resource not found")
            parts.append(part)
        if not parts or parts == ["index.html"]:
            parts = [self.server.entry_document]
        candidate = self.frontend_root.joinpath(*parts)
        try:
            resolved = candidate.resolve(strict=False)
        except OSError as exc:
            raise ApiError(404, "static resource not found") from exc
        if resolved != self.frontend_root and self.frontend_root not in resolved.parents:
            raise ApiError(404, "static resource not found")
        if not resolved.is_file():
            raise ApiError(404, "static resource not found")
        return resolved

    def _serve_static(self, raw_path: str, head_only: bool = False) -> None:
        resolved = self._resolve_static(raw_path)
        content_type, _encoding = mimetypes.guess_type(str(resolved))
        if resolved.suffix.lower() in {".js", ".mjs"}:
            content_type = "text/javascript"
        elif resolved.suffix.lower() == ".svg":
            content_type = "image/svg+xml"
        if content_type is None:
            content_type = "application/octet-stream"
        if content_type.startswith("text/") and "charset=" not in content_type:
            content_type += "; charset=utf-8"

        try:
            size = resolved.stat().st_size
            stream = resolved.open("rb")
        except OSError as exc:
            raise ApiError(404, "static resource not found") from exc
        with stream:
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(size))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", STATIC_CSP)
            for name, value in SECURITY_HEADERS.items():
                self.send_header(name, value)
            self.end_headers()
            if not head_only:
                try:
                    while True:
                        chunk = stream.read(64 * 1024)
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    pass


def create_server(
    host: str = "127.0.0.1",
    port: int = DEFAULT_PORT,
    scenario_dir: str | Path | None = None,
    frontend_dir: str | Path | None = None,
    simulation_factory: Callable[..., Any] | None = None,
    benchmark_runner: Callable[..., dict] | None = None,
    *,
    entry_document: str | None = None,
    public_domain: str | None = None,
) -> SwitchyardHTTPServer:
    """Validate startup inputs, construct the service, and bind its address."""
    if public_domain is not None:
        public_domain = public_domain.lower()
        labels = public_domain.split(".")
        if len(public_domain) > 253 or not all(
            re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in labels
        ):
            raise StartupError("RAILWAY_PUBLIC_DOMAIN must be a hostname without a scheme, port, or path.")
    if not _is_loopback_host(host) and (host != "0.0.0.0" or public_domain is None):
        raise StartupError(
            f"Refusing to bind non-loopback host {host!r}. "
            "Use a loopback host, or configure a Railway public domain for 0.0.0.0."
        )
    if type(port) is not int or not 0 <= port <= 65535:
        raise StartupError("Internal port must be an integer between 0 and 65535")

    scenario_path = Path(scenario_dir) if scenario_dir is not None else DEFAULT_SCENARIO_DIR
    assets = Path(frontend_dir) if frontend_dir is not None else DEFAULT_FRONTEND_DIR
    if entry_document is None:
        entry_document = "map-demo/index.html" if frontend_dir is None else "index.html"
    frontend_path = validate_frontend(assets, entry_document)

    if simulation_factory is None or benchmark_runner is None:
        integrated_simulation, integrated_runner = load_integrations()
        if simulation_factory is None:
            simulation_factory = integrated_simulation
        if benchmark_runner is None:
            benchmark_runner = integrated_runner

    service = SwitchyardService(
        scenario_path,
        simulation_factory=simulation_factory,
        benchmark_runner=benchmark_runner,
        autostart=True,
    )
    try:
        handler = SwitchyardHandler
        if entry_document == "map-demo/index.html":
            map_module_dir = str(DEFAULT_FRONTEND_DIR / "map-demo")
            if map_module_dir not in sys.path:
                sys.path.insert(0, map_module_dir)
            from serve import geographic_handler
            handler = geographic_handler(sys.modules[__name__], frontend_path / "map-demo")
        return SwitchyardHTTPServer((host, port), handler, service, frontend_path, entry_document, public_domain)
    except OSError as exc:
        if exc.errno == errno.EADDRINUSE:
            raise StartupError(
                f"Port {port} on {host} is already in use. Stop the other local "
                "process or restart with PORT=<free-port>."
            ) from exc
        raise StartupError(
            f"Cannot bind address {host}:{port}: {exc.strerror or exc}. Check the host and PORT value."
        ) from exc


def main() -> int:
    try:
        port = parse_port(os.environ.get("PORT"))
        public_domain = os.environ.get("RAILWAY_PUBLIC_DOMAIN") or None
        host = "0.0.0.0" if public_domain else "127.0.0.1"
        httpd = create_server(host=host, port=port, public_domain=public_domain)
    except StartupError as exc:
        print(f"Switchyard startup error: {exc}", file=sys.stderr)
        return 2

    actual_port = httpd.server_address[1]
    print(f"Switchyard Manhattan at http://{host}:{actual_port}/ (Ctrl+C to stop)")
    try:
        httpd.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        print("\nSwitchyard shutting down.")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
