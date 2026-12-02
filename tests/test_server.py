"""HTTP service regression tests using independent simulator and runner stubs.

These tests intentionally do not import backend.simulation or benchmarks.runner.
They pin the frozen HTTP contract, input hardening, process startup behavior, and
isolation of the live simulation from benchmark execution.
"""

from __future__ import annotations

import copy
import http.client
import json
import os
import socket
import subprocess
import tempfile
import threading
import time
import unittest
import unittest.mock
from pathlib import Path

from backend import server


PERIODS = ("morning", "daytime", "evening", "night")


def make_case(
    scenario_id: str,
    difficulty: str = "easy",
    period: str = "morning",
    seed: int = 3,
    deadline: float = 123,
) -> dict:
    """Return a small structurally valid v2 case for the independent stubs."""
    travel = {"morning": 2.0, "daytime": 3.0, "evening": 4.0, "night": 1.5}
    case = {
        "version": 2,
        "id": scenario_id,
        "title": f"{scenario_id.replace('_', ' ').title()} network",
        "difficulty": difficulty,
        "period": period,
        "deadline_minutes": deadline,
        "seed": seed,
        "nodes": [
            {"id": "A", "x_km": 0.0, "y_km": 0.0},
            {"id": "B", "x_km": 1.0, "y_km": 0.0},
        ],
        "edges": [
            {
                "id": "AB",
                "from": "A",
                "to": "B",
                "distance_km": 1.0,
                "travel_minutes": dict(travel),
            },
            {
                "id": "BA",
                "from": "B",
                "to": "A",
                "distance_km": 1.0,
                "travel_minutes": dict(travel),
            },
        ],
        "stations": [
            {
                "id": "s1",
                "node_id": "A",
                "kind": "residential",
                "available": 6,
                "target": 5,
            },
            {
                "id": "s2",
                "node_id": "B",
                "kind": "transit",
                "available": 4,
                "target": 5,
            },
        ],
        "trucks": [
            {"id": "v0", "start_node_id": "A", "capacity": 10, "initial_load": 0}
        ],
        "events": [],
        "target_profiles": {
            "morning": {"s1": 5, "s2": 5},
            "daytime": {"s1": 8, "s2": 2},
            "evening": {"s1": 4, "s2": 6},
            "night": {"s1": 5, "s2": 5},
        },
    }
    return case


class StubSimulation:
    """Small stateful stand-in exposing the frozen simulation call surface."""

    instances = []
    _instances_lock = threading.Lock()

    def __init__(self, case, algorithm="hill", seed=0, budget=60):
        self.case = copy.deepcopy(case)
        self.algorithm = algorithm
        self.seed = seed
        self.budget = budget
        self.minute = 0.0
        self.step_calls = []
        self.event_calls = []
        self.closed = []
        self.traffic = {}
        self._active_write = False
        with self._instances_lock:
            type(self).instances.append(self)

    @classmethod
    def reset_instances(cls):
        with cls._instances_lock:
            cls.instances = []

    @classmethod
    def latest(cls):
        with cls._instances_lock:
            return cls.instances[-1]

    def _write_guard(self):
        if self._active_write:
            raise RuntimeError("overlapping simulation write")
        # Make an unsynchronized overlap highly probable even though the GIL
        # serializes individual bytecodes.
        time.sleep(0.002)
        self._active_write = True

    def _write_unguard(self):
        self._active_write = False

    def snapshot(self):
        inventory = {
            station["id"]: station["available"] for station in self.case["stations"]
        }
        vehicles = [
            {
                "id": truck["id"],
                "node": truck["start_node_id"],
                "load": truck.get("initial_load", 0),
                "edge_id": None,
                "progress": 0.0,
                "destination": None,
                "eta": None,
            }
            for truck in self.case["trucks"]
        ]
        return {
            "scenario": copy.deepcopy(self.case),
            "algorithm": self.algorithm,
            "minute": self.minute,
            "status": "ready" if self.minute == 0 else "running",
            "inventory": inventory,
            "vehicles": vehicles,
            "routes": [],
            "trace": [],
            "closed": list(self.closed),
            "traffic": dict(self.traffic),
            "metrics": {
                "distance_km": 0.0,
                "makespan_minutes": self.minute,
                "remaining": 0,
                "balanced": len(inventory),
                "utilization": 0.0,
                "deadline_ok": True,
                "planned_distance_km": 0.0,
                "planned_makespan_minutes": 0.0,
            },
            "inspector": {
                "algorithm": self.algorithm,
                "latency_ms": 0.0,
                "history": [],
                "expanded": [],
                "unassigned": 0,
            },
            "incidents": [],
        }

    def step(self, minutes):
        self._write_guard()
        try:
            time.sleep(0.004)
            self.minute += minutes
            self.step_calls.append(minutes)
            return self.snapshot()
        finally:
            self._write_unguard()

    def event(self, kind, edge_ids, factor=1.0):
        self._write_guard()
        try:
            time.sleep(0.004)
            self.event_calls.append((kind, list(edge_ids), factor))
            if kind == "close":
                for edge_id in edge_ids:
                    if edge_id not in self.closed:
                        self.closed.append(edge_id)
            elif kind == "open":
                self.closed = [edge_id for edge_id in self.closed if edge_id not in edge_ids]
            elif kind == "traffic":
                for edge_id in edge_ids:
                    self.traffic[edge_id] = factor
            return self.snapshot()
        finally:
            self._write_unguard()


class StubRunner:
    """Benchmark runner stub that deliberately mutates its input copy."""

    def __init__(self):
        self.calls = []
        self.lock = threading.Lock()

    def __call__(self, case, algorithm="hill", seed=0, budget=60):
        original_id = case["id"]
        with self.lock:
            self.calls.append(
                {
                    "case": copy.deepcopy(case),
                    "algorithm": algorithm,
                    "seed": seed,
                    "budget": budget,
                }
            )
        case["id"] = f"{original_id}-mutated-by-runner"
        case["stations"][0]["available"] = -999
        return {
            "scenario_id": original_id,
            "algorithm": algorithm,
            "seed": seed,
            "metrics": {
                "valid": True,
                "complete": True,
                "deadline_ok": True,
                "errors": [],
                "distance_km": 1.0,
                "makespan_minutes": 2.0,
                "remaining": 0,
                "inventory": {},
                "loads": {},
            },
            "runtime_ms": 1.0,
            "replan_ms": 0.0,
            "convergence": [],
            "routes": [],
            "trace": [],
        }


class ServerTestCase(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.root = Path(self.tempdir.name)
        self.scenario_dir = self.root / "scenarios"
        self.frontend_dir = self.root / "frontend"
        self.scenario_dir.mkdir()
        self.frontend_dir.mkdir()

        self.easy_case = make_case("easy", difficulty="easy", seed=3)
        self.medium_case = make_case("medium", difficulty="medium", seed=21)
        self._write_scenario("easy.json", self.easy_case)
        self._write_scenario("medium.json", self.medium_case)

        (self.frontend_dir / "index.html").write_text(
            "<!doctype html><title>test frontend</title>", encoding="utf-8"
        )
        (self.frontend_dir / "app.js").write_text(
            "export const testFixtureBoundary = true;\n", encoding="utf-8"
        )
        (self.frontend_dir / "linked-secret.txt").symlink_to(
            self.scenario_dir / "medium.json"
        )

        StubSimulation.reset_instances()
        self.runner = StubRunner()
        self.httpd = server.create_server(
            host="127.0.0.1",
            port=0,
            scenario_dir=self.scenario_dir,
            frontend_dir=self.frontend_dir,
            simulation_factory=StubSimulation,
            benchmark_runner=self.runner,
        )
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(
            target=lambda: self.httpd.serve_forever(poll_interval=0.02),
            name="test-switchyard-server",
            daemon=True,
        )
        self.thread.start()
        self.addCleanup(self._stop_server)

    def _stop_server(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=3)

    def _write_scenario(self, name: str, case: dict):
        (self.scenario_dir / name).write_text(json.dumps(case), encoding="utf-8")

    def request(self, method: str, path: str, body=None, headers=None, raw_body=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        outgoing_headers = dict(headers or {})
        if raw_body is not None:
            payload = raw_body
        elif body is not None:
            payload = json.dumps(body).encode("utf-8")
            outgoing_headers.setdefault("Content-Type", "application/json")
            outgoing_headers.setdefault("Accept", "application/json")
        else:
            payload = None
        connection.request(method, path, body=payload, headers=outgoing_headers)
        response = connection.getresponse()
        data = response.read()
        result = (response.status, dict(response.getheaders()), data)
        connection.close()
        return result

    def json_request(self, method: str, path: str, body=None, headers=None, raw_body=None):
        status, response_headers, data = self.request(
            method, path, body=body, headers=headers, raw_body=raw_body
        )
        try:
            payload = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            self.fail(f"response is not JSON: status={status}, body={data!r}: {exc}")
        return status, response_headers, payload

    def post_json(self, path: str, body, headers=None):
        return self.json_request("POST", path, body=body, headers=headers)

    def assert_error_shape(self, payload):
        self.assertIsInstance(payload, dict)
        self.assertIsInstance(payload.get("error"), str)
        self.assertTrue(payload["error"])

    def test_health_catalog_and_medium_autostart(self):
        status, _, health = self.json_request("GET", "/health")
        self.assertEqual(status, 200)
        self.assertEqual(health, {"status": "ok"})

        status, _, catalog = self.json_request("GET", "/api/scenarios")
        self.assertEqual(status, 200)
        self.assertEqual(catalog["algorithms"], ["greedy", "hill", "anneal"])
        self.assertEqual(catalog["default_algorithm"], "hill")
        self.assertEqual(catalog["default_scenario"], "medium")
        by_id = {item["id"]: item for item in catalog["scenarios"]}
        self.assertEqual(set(by_id), {"easy", "medium"})
        self.assertEqual(by_id["medium"]["difficulty"], "medium")
        self.assertEqual(by_id["medium"]["period"], "morning")
        self.assertIn("title", by_id["medium"])

        status, _, snapshot = self.json_request("GET", "/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(snapshot["scenario"]["id"], "medium")
        self.assertEqual(snapshot["algorithm"], "hill")
        self.assertEqual(snapshot["minute"], 0)
        first = StubSimulation.latest()
        self.assertEqual(first.case["id"], "medium")
        self.assertEqual(first.seed, 21)

    def test_state_is_read_only(self):
        before = StubSimulation.latest()
        first_status, _, first = self.json_request("GET", "/api/state")
        second_status, _, second = self.json_request("GET", "/api/state")
        self.assertEqual((first_status, second_status), (200, 200))
        self.assertEqual(first, second)
        self.assertEqual(before.step_calls, [])
        self.assertEqual(before.event_calls, [])
        self.assertEqual(before.minute, 0)

    def test_reset_applies_period_deadline_and_target_profile(self):
        status, _, snapshot = self.post_json(
            "/api/reset",
            {
                "scenario_id": "easy",
                "algorithm": "anneal",
                "seed": 7,
                "period": "daytime",
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(snapshot["scenario"]["id"], "easy")
        self.assertEqual(snapshot["scenario"]["period"], "daytime")
        self.assertEqual(snapshot["scenario"]["deadline_minutes"], 420)
        targets = {
            station["id"]: station["target"]
            for station in snapshot["scenario"]["stations"]
        }
        self.assertEqual(targets, {"s1": 8, "s2": 2})
        latest = StubSimulation.latest()
        self.assertEqual(latest.algorithm, "anneal")
        self.assertEqual(latest.seed, 7)

        status, _, reset_back = self.post_json(
            "/api/reset", {"scenario_id": "easy", "algorithm": "greedy"}
        )
        self.assertEqual(status, 200)
        original_targets = {
            station["id"]: station["target"]
            for station in reset_back["scenario"]["stations"]
        }
        self.assertEqual(original_targets, {"s1": 5, "s2": 5})
        self.assertEqual(reset_back["scenario"]["deadline_minutes"], 123)

    def test_reset_same_period_preserves_case_deadline(self):
        status, _, snapshot = self.post_json(
            "/api/reset",
            {
                "scenario_id": "easy",
                "algorithm": "hill",
                "period": "morning",
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(snapshot["scenario"]["period"], "morning")
        self.assertEqual(snapshot["scenario"]["deadline_minutes"], 123)

    def test_reset_input_validation(self):
        bad_bodies = [
            ({}, "missing scenario_id"),
            ({"scenario_id": "easy"}, "missing algorithm"),
            ({"scenario_id": "easy", "algorithm": "hill", "period": "midday"}, "bad period"),
            ({"scenario_id": "easy", "algorithm": "hill", "seed": -1}, "negative seed"),
            ({"scenario_id": "easy", "algorithm": "hill", "seed": 1.5}, "nonintegral seed"),
            ({"scenario_id": "easy", "algorithm": "hill", "seed": 2**31}, "oversized seed"),
            ({"scenario_id": "easy", "algorithm": "hill", "extra": True}, "unknown key"),
        ]
        for body, label in bad_bodies:
            with self.subTest(label=label):
                status, _, payload = self.post_json("/api/reset", body)
                self.assertEqual(status, 400)
                self.assert_error_shape(payload)

        for body in (
            {"scenario_id": "missing", "algorithm": "hill"},
            {"scenario_id": "../medium", "algorithm": "hill"},
        ):
            with self.subTest(body=body):
                status, _, payload = self.post_json("/api/reset", body)
                self.assertEqual(status, 404)
                self.assert_error_shape(payload)

    def test_step_numeric_bounds_and_live_minutes(self):
        status, _, first = self.post_json("/api/step", {"minutes": 1.5})
        self.assertEqual(status, 200)
        self.assertEqual(first["minute"], 1.5)
        status, _, second = self.post_json("/api/step", {"minutes": 0.25})
        self.assertEqual(status, 200)
        self.assertEqual(second["minute"], 1.75)

        for minutes in (0, -1, 600.1, "1", True, None):
            with self.subTest(minutes=minutes):
                status, _, payload = self.post_json("/api/step", {"minutes": minutes})
                self.assertEqual(status, 400)
                self.assert_error_shape(payload)
        self.assertEqual(StubSimulation.latest().minute, 1.75)

        status, _, boundary = self.post_json("/api/step", {"minutes": 598.25})
        self.assertEqual(status, 200)
        self.assertEqual(boundary["minute"], 600)

    def test_event_validation_and_live_road_state(self):
        status, _, closed = self.post_json(
            "/api/event", {"kind": "close", "edge_ids": ["AB"]}
        )
        self.assertEqual(status, 200)
        self.assertEqual(closed["closed"], ["AB"])

        status, _, traffic = self.post_json(
            "/api/event", {"kind": "traffic", "edge_ids": ["AB", "BA"], "factor": 1.5}
        )
        self.assertEqual(status, 200)
        self.assertEqual(traffic["traffic"], {"AB": 1.5, "BA": 1.5})
        self.assertEqual(
            StubSimulation.latest().event_calls,
            [("close", ["AB"], 1.0), ("traffic", ["AB", "BA"], 1.5)],
        )

        invalid = [
            {"kind": "repair", "edge_ids": ["AB"]},
            {"kind": "close", "edge_ids": []},
            {"kind": "close", "edge_ids": ["AB", "AB"]},
            {"kind": "close", "edge_ids": ["missing"]},
            {"kind": "traffic", "edge_ids": ["AB"], "factor": 0},
            {"kind": "traffic", "edge_ids": ["AB"], "factor": -1},
            {"kind": "traffic", "edge_ids": ["AB"], "factor": 10.1},
            {"kind": "traffic", "edge_ids": ["AB"], "factor": "fast"},
            {"kind": "close", "edge_ids": "AB"},
        ]
        for body in invalid:
            with self.subTest(body=body):
                status, _, payload = self.post_json("/api/event", body)
                self.assertEqual(status, 400)
                self.assert_error_shape(payload)

    def test_benchmark_is_cartesian_separate_and_non_mutating(self):
        status, _, stepped = self.post_json("/api/step", {"minutes": 2})
        self.assertEqual(status, 200)
        self.assertEqual(stepped["minute"], 2)

        status, _, result = self.post_json(
            "/api/benchmark",
            {
                "scenario_ids": ["easy", "medium"],
                "algorithms": ["greedy", "hill"],
                "seeds": [0, 7],
            },
        )
        self.assertEqual(status, 200)
        self.assertIn("results", result)
        observed = [
            (row["scenario_id"], row["algorithm"], row["seed"]) for row in result["results"]
        ]
        self.assertEqual(
            observed,
            [
                ("easy", "greedy", 0),
                ("easy", "greedy", 7),
                ("easy", "hill", 0),
                ("easy", "hill", 7),
                ("medium", "greedy", 0),
                ("medium", "greedy", 7),
                ("medium", "hill", 0),
                ("medium", "hill", 7),
            ],
        )
        self.assertEqual(len(self.runner.calls), 8)
        self.assertEqual(
            [call["case"]["id"] for call in self.runner.calls],
            ["easy"] * 4 + ["medium"] * 4,
        )

        status, _, state = self.json_request("GET", "/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(state["minute"], 2)
        self.assertEqual(state["scenario"]["id"], "medium")
        self.assertEqual(state["scenario"]["stations"][0]["available"], 6)

        status, _, easy_reset = self.post_json(
            "/api/reset", {"scenario_id": "easy", "algorithm": "greedy"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(easy_reset["scenario"]["id"], "easy")
        self.assertEqual(easy_reset["scenario"]["stations"][0]["available"], 6)

    def test_benchmark_input_validation(self):
        invalid = [
            ({"scenario_ids": [], "algorithms": ["hill"]}, 400),
            ({"scenario_ids": ["easy"], "algorithms": []}, 400),
            ({"scenario_ids": ["easy"], "algorithms": ["unknown"]}, 400),
            ({"scenario_ids": ["missing"], "algorithms": ["hill"]}, 404),
            ({"scenario_ids": "easy", "algorithms": ["hill"]}, 400),
            ({"scenario_ids": ["easy"], "algorithms": ["hill"], "seeds": [-1]}, 400),
            ({"scenario_ids": ["easy"], "algorithms": ["hill"], "seeds": [1.5]}, 400),
            ({"scenario_ids": ["easy"], "algorithms": ["hill"], "seeds": "0"}, 400),
        ]
        for body, expected in invalid:
            with self.subTest(body=body):
                status, _, payload = self.post_json("/api/benchmark", body)
                self.assertEqual(status, expected)
                self.assert_error_shape(payload)

    def test_simulation_writes_are_serialized(self):
        thread_count = 8
        statuses = []
        errors = []

        def advance(index):
            try:
                status, _, payload = self.post_json("/api/step", {"minutes": 0.5})
                statuses.append(status)
                if status != 200:
                    errors.append(payload)
            except Exception as exc:  # pragma: no cover - diagnostic path
                errors.append(str(exc))

        threads = [
            threading.Thread(target=advance, args=(index,), name=f"step-{index}")
            for index in range(thread_count)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=5)

        self.assertFalse(errors, errors)
        self.assertEqual(sorted(statuses), [200] * thread_count)
        latest = StubSimulation.latest()
        self.assertEqual(len(latest.step_calls), thread_count)
        self.assertAlmostEqual(latest.minute, thread_count * 0.5)

    def test_static_frontend_and_path_containment(self):
        status, headers, body = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"test frontend", body)
        self.assertTrue(headers["Content-Type"].startswith("text/html"))
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertIn("style-src 'self' 'unsafe-inline'", headers["Content-Security-Policy"])

        status, headers, body = self.request("GET", "/app.js")
        self.assertEqual(status, 200)
        self.assertIn(b"testFixtureBoundary", body)
        self.assertIn("javascript", headers["Content-Type"])

        for path in (
            "/../docs/contracts.md",
            "/%2e%2e/docs/contracts.md",
            "/%2E%2E%2Fdocs%2Fcontracts.md",
            "/backend/server.py",
            "/linked-secret.txt",
            "/%00",
        ):
            with self.subTest(path=path):
                status, _, _ = self.request("GET", path)
                self.assertEqual(status, 404)

        status, _, _ = self.request("POST", "/app.js", body={})
        self.assertEqual(status, 405)

    def test_write_host_must_remain_loopback_even_without_origin(self):
        hostile_host = f"rebind.example:{self.port}"
        status, _headers, payload = self.post_json(
            "/api/step",
            {"minutes": 1},
            headers={"Host": hostile_host},
        )
        self.assertEqual(status, 403)
        self.assert_error_shape(payload)

    def test_json_body_hardening(self):
        examples = [
            (b"{", "malformed"),
            (b"[]", "top-level array"),
            (b'{"minutes":1,"minutes":2}', "duplicate keys"),
            (b'{"minutes":NaN}', "NaN"),
            (b'{"minutes":Infinity}', "Infinity"),
            (b'\xff\xfe', "invalid utf-8"),
        ]
        for raw, label in examples:
            with self.subTest(label=label):
                status, _, payload = self.json_request(
                    "POST",
                    "/api/step",
                    raw_body=raw,
                    headers={"Content-Type": "application/json"},
                )
                self.assertEqual(status, 400)
                self.assert_error_shape(payload)

        status, _, payload = self.json_request(
            "POST",
            "/api/step",
            raw_body=b'{"minutes":1}',
            headers={"Content-Type": "text/plain"},
        )
        self.assertEqual(status, 400)
        self.assert_error_shape(payload)

        oversized = b'{"minutes":1,"padding":"' + b"x" * (64 * 1024) + b'"}'
        status, _, payload = self.json_request(
            "POST",
            "/api/step",
            raw_body=oversized,
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(status, 413)
        self.assert_error_shape(payload)

    def test_conflicting_content_length_headers_are_rejected(self):
        body = b'{"minutes":1}'
        request = (
            b"POST /api/step HTTP/1.1\r\n"
            + f"Host: 127.0.0.1:{self.port}\r\n".encode("ascii")
            + b"Content-Type: application/json\r\n"
            + b"Content-Length: 13\r\n"
            + b"Content-Length: 14\r\n"
            + b"Connection: close\r\n\r\n"
            + body
        )
        with socket.create_connection(("127.0.0.1", self.port), timeout=5) as client:
            client.sendall(request)
            response = b""
            while True:
                chunk = client.recv(4096)
                if not chunk:
                    break
                response += chunk
        head, _, response_body = response.partition(b"\r\n\r\n")
        status = int(head.split()[1])
        self.assertEqual(status, 400)
        self.assert_error_shape(json.loads(response_body.decode("utf-8")))

    def test_deeply_nested_json_is_a_client_error_not_a_crash(self):
        depth = 1100
        raw = ("{\"minutes\":" + "[" * depth + "1" + "]" * depth + "}").encode("utf-8")
        status, _headers, payload = self.json_request(
            "POST",
            "/api/step",
            raw_body=raw,
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(status, 400)
        self.assert_error_shape(payload)

    def test_oversized_integer_literals_are_rejected_as_client_input(self):
        huge = 10 ** 1000
        cases = [
            ("/api/reset", {"scenario_id": "medium", "algorithm": "hill", "seed": huge}),
            ("/api/step", {"minutes": huge}),
            ("/api/event", {"kind": "traffic", "edge_ids": ["AB"], "factor": huge}),
            ("/api/benchmark", {"scenario_ids": ["medium"], "algorithms": ["hill"], "seeds": [huge]}),
        ]
        for path, body in cases:
            with self.subTest(path=path):
                status, _headers, payload = self.json_request("POST", path, body)
                self.assertEqual(status, 400)
                self.assert_error_shape(payload)

    def test_same_origin_writes(self):
        status, _, _ = self.post_json("/api/step", {"minutes": 1})
        self.assertEqual(status, 200)

        matching = {"Origin": f"http://127.0.0.1:{self.port}"}
        status, _, stepped = self.post_json("/api/step", {"minutes": 1}, headers=matching)
        self.assertEqual(status, 200)
        self.assertEqual(stepped["minute"], 2)

        before = StubSimulation.latest().minute
        for headers in (
            {"Origin": "http://evil.example"},
            {"Origin": f"http://localhost:{self.port}"},
            {"Sec-Fetch-Site": "cross-site"},
        ):
            with self.subTest(headers=headers):
                status, _, payload = self.post_json(
                    "/api/step", {"minutes": 1}, headers=headers
                )
                self.assertEqual(status, 403)
                self.assert_error_shape(payload)
        self.assertEqual(StubSimulation.latest().minute, before)

    def test_api_not_found_method_and_error_json(self):
        status, _, payload = self.json_request("GET", "/api/not-a-route")
        self.assertEqual(status, 404)
        self.assert_error_shape(payload)

        for method, path in (("POST", "/api/state"), ("GET", "/api/reset")):
            with self.subTest(method=method, path=path):
                status, _, payload = self.json_request(method, path, body={} if method == "POST" else None)
                self.assertEqual(status, 405)
                self.assert_error_shape(payload)

        for method in ("PUT", "PATCH", "DELETE", "OPTIONS", "TRACE"):
            with self.subTest(method=method):
                status, _, payload = self.json_request(method, "/api/state")
                self.assertEqual(status, 405)
                self.assert_error_shape(payload)


class StartupTest(unittest.TestCase):
    def make_layout(self, include_frontend=True):
        tempdir = tempfile.TemporaryDirectory()
        root = Path(tempdir.name)
        scenario_dir = root / "scenarios"
        scenario_dir.mkdir()
        frontend_dir = root / "frontend"
        if include_frontend:
            frontend_dir.mkdir()
            (frontend_dir / "index.html").write_text("ok", encoding="utf-8")
        self.addCleanup(tempdir.cleanup)
        return root, scenario_dir, frontend_dir

    def create(self, scenario_dir, frontend_dir, port=0, **kwargs):
        return server.create_server(
            host="127.0.0.1",
            port=port,
            scenario_dir=scenario_dir,
            frontend_dir=frontend_dir,
            simulation_factory=StubSimulation,
            benchmark_runner=StubRunner(),
            **kwargs,
        )

    def test_port_validation_messages(self):
        self.assertEqual(server.parse_port(None), 8765)
        self.assertEqual(server.parse_port("8766"), 8766)
        for value, pattern in (
            ("not-a-number", "integer"),
            ("0", "1.*65535"),
            ("65536", "1.*65535"),
        ):
            with self.subTest(value=value):
                with self.assertRaisesRegex(server.StartupError, pattern):
                    server.parse_port(value)

    def test_missing_or_invalid_inputs_fail_before_serving(self):
        root, scenario_dir, frontend_dir = self.make_layout()
        missing = root / "missing"
        with self.assertRaisesRegex(server.StartupError, "Scenario directory"):
            self.create(missing, frontend_dir)

        with self.assertRaisesRegex(server.StartupError, "No scenario JSON"):
            self.create(scenario_dir, frontend_dir)

        (scenario_dir / "broken.json").write_text("{", encoding="utf-8")
        with self.assertRaisesRegex(server.StartupError, "broken.json"):
            self.create(scenario_dir, frontend_dir)

    def test_structurally_incomplete_scenario_fails_before_serving(self):
        _, scenario_dir, frontend_dir = self.make_layout()
        incomplete = make_case("incomplete", difficulty="medium")
        del incomplete["version"]
        (scenario_dir / "incomplete.json").write_text(json.dumps(incomplete), encoding="utf-8")
        with self.assertRaisesRegex(server.StartupError, "version"):
            self.create(scenario_dir, frontend_dir)

        incomplete = make_case("incomplete", difficulty="medium")
        incomplete["nodes"] = {"id": "A"}
        (scenario_dir / "incomplete.json").write_text(json.dumps(incomplete), encoding="utf-8")
        with self.assertRaisesRegex(server.StartupError, "nodes"):
            self.create(scenario_dir, frontend_dir)

    def test_duplicate_scenario_ids_fail_cleanly(self):
        _, scenario_dir, frontend_dir = self.make_layout()
        for name in ("one.json", "two.json"):
            (scenario_dir / name).write_text(
                json.dumps(make_case("duplicate")), encoding="utf-8"
            )
        with self.assertRaisesRegex(server.StartupError, "duplicate"):
            self.create(scenario_dir, frontend_dir)

    def test_integration_import_failure_is_actionable_not_a_traceback(self):
        real_import = __import__

        def broken_import(name, globals=None, locals=None, fromlist=(), level=0):
            if name == "backend.simulation":
                raise RuntimeError("peer module exploded")
            return real_import(name, globals, locals, fromlist, level)

        with unittest.mock.patch("builtins.__import__", side_effect=broken_import):
            with self.assertRaisesRegex(server.StartupError, "backend/simulation.py"):
                server.load_integrations()

    def test_missing_frontend_is_actionable(self):
        _, scenario_dir, frontend_dir = self.make_layout(include_frontend=False)
        (scenario_dir / "medium.json").write_text(
            json.dumps(make_case("medium", difficulty="medium")), encoding="utf-8"
        )
        with self.assertRaisesRegex(server.StartupError, "Frontend"):
            self.create(scenario_dir, frontend_dir)

    def test_port_in_use_is_actionable(self):
        _, scenario_dir, frontend_dir = self.make_layout()
        (scenario_dir / "medium.json").write_text(
            json.dumps(make_case("medium", difficulty="medium")), encoding="utf-8"
        )
        blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.addCleanup(blocker.close)
        blocker.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        blocker.bind(("127.0.0.1", 0))
        blocker.listen(1)
        port = blocker.getsockname()[1]
        with self.assertRaises(server.StartupError) as caught:
            self.create(scenario_dir, frontend_dir, port=port)
        message = str(caught.exception)
        self.assertIn("already in use", message)
        self.assertIn("PORT", message)

    def test_start_script_is_executable_and_shell_valid(self):
        root = Path(server.__file__).resolve().parents[1]
        script = root / "start.sh"
        self.assertTrue(script.exists(), "root start.sh is missing")
        self.assertTrue(os.access(script, os.X_OK), "start.sh must be executable")
        completed = subprocess.run(
            ["sh", "-n", str(script)], capture_output=True, text=True, check=False
        )
        self.assertEqual(
            completed.returncode,
            0,
            f"start.sh shell syntax failed:\n{completed.stderr}",
        )
        contents = script.read_text(encoding="utf-8")
        self.assertIn("PORT", contents)
        self.assertIn("backend/server.py", contents)


if __name__ == "__main__":
    unittest.main()
