"""Regression tests for the original benchmark corpus and batch runner.

The structural tests are intentionally independent of the solver and simulator.
The integration matrix at the end activates only when the peer-owned integrated
modules are present in this worktree.
"""

from __future__ import annotations

import copy
import csv
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from collections import defaultdict, deque
from heapq import heappop, heappush
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCENARIO_DIR = ROOT / "benchmarks" / "scenarios"
PERIODS = ("morning", "daytime", "evening", "night")

BASE_CASES = {
    "easy_mill_district_morning": "easy",
    "medium_canal_bend_daytime": "medium",
    "hard_volga_heights_evening": "hard",
}

STRESS_CASES = {
    "stress_disconnected_morning",
    "stress_inaccessible_deficit_daytime",
    "stress_simultaneous_closures_evening",
    "stress_mid_edge_closure_morning",
    "stress_full_capacity_daytime",
    "stress_large_imbalance_evening",
    "stress_severe_congestion_morning",
    "stress_impossible_deadline_daytime",
    "stress_repeated_replans_night",
    "stress_zero_night",
}

CORPUS_CASES = set(BASE_CASES) | STRESS_CASES


def read_case(case_id: str) -> dict:
    return json.loads((SCENARIO_DIR / f"{case_id}.json").read_text(encoding="utf-8"))


def undirected_components(case: dict) -> list[set[str]]:
    adjacency: dict[str, set[str]] = defaultdict(set)
    for edge in case["edges"]:
        adjacency[edge["from"]].add(edge["to"])
        adjacency[edge["to"]].add(edge["from"])
    unseen = {node["id"] for node in case["nodes"]}
    components = []
    while unseen:
        start = unseen.pop()
        component = {start}
        queue = deque([start])
        while queue:
            node = queue.popleft()
            for following in adjacency[node]:
                if following in unseen:
                    unseen.remove(following)
                    component.add(following)
                    queue.append(following)
        components.append(component)
    return components


def directed_reachable(case: dict, start: str) -> set[str]:
    adjacency: dict[str, set[str]] = defaultdict(set)
    for edge in case["edges"]:
        adjacency[edge["from"]].add(edge["to"])
    seen = {start}
    queue = deque([start])
    while queue:
        node = queue.popleft()
        for following in adjacency[node]:
            if following not in seen:
                seen.add(following)
                queue.append(following)
    return seen


def fastest_path_edges(case: dict, start: str, goal: str) -> list[str] | None:
    """Small deterministic Dijkstra helper used only by these regression tests."""
    outgoing: dict[str, list[dict]] = defaultdict(list)
    for edge in case["edges"]:
        outgoing[edge["from"]].append(edge)
    queue = [(0.0, (), start)]
    best: dict[str, tuple[float, tuple[str, ...]]] = {start: (0.0, ())}
    while queue:
        minutes, path, node = heappop(queue)
        if best.get(node) != (minutes, path):
            continue
        if node == goal:
            return list(path)
        for edge in outgoing[node]:
            edge_path = (*path, edge["id"])
            candidate = (minutes + float(edge["travel_minutes"][case["period"]]), edge_path)
            if candidate < best.get(edge["to"], (float("inf"), ())):
                best[edge["to"]] = candidate
                heappush(queue, (candidate[0], candidate[1], edge["to"]))
    return None


def trace_has_inflight_at(trace: list[dict], minute: float) -> bool:
    """Return whether any accepted entered edge straddles ``minute``."""
    in_flight: dict[str, tuple[str, float]] = {}
    for record in trace:
        if record.get("type") == "enter":
            in_flight[record["truck_id"]] = (record["edge_id"], float(record["minute"]))
        elif record.get("type") == "exit":
            entry = in_flight.pop(record["truck_id"], None)
            if entry and entry[1] < minute < float(record["minute"]):
                return True
    return False


class ScenarioCorpusTest(unittest.TestCase):
    def test_required_original_files_exist(self):
        missing = [case_id for case_id in sorted(CORPUS_CASES) if not (SCENARIO_DIR / f"{case_id}.json").exists()]
        self.assertEqual([], missing)
        for owned in ("generate.py", "runner.py", "README.md"):
            self.assertTrue((ROOT / "benchmarks" / owned).exists(), owned)

    def test_every_case_is_conserved_v2_with_four_period_weights(self):
        for case_id in sorted(CORPUS_CASES | {"junction"}):
            with self.subTest(case_id=case_id):
                case = read_case(case_id)
                self.assertEqual(2, case["version"])
                self.assertEqual(case_id, case["id"])
                self.assertIn(case["period"], PERIODS)
                self.assertIsInstance(case["seed"], int)
                self.assertGreater(case["deadline_minutes"], 0)

                node_ids = [node["id"] for node in case["nodes"]]
                self.assertEqual(len(node_ids), len(set(node_ids)))
                self.assertTrue(all(isinstance(node.get("x_km"), (int, float)) and node.get("x_km") >= 0 for node in case["nodes"]))
                self.assertTrue(all(isinstance(node.get("y_km"), (int, float)) and node.get("y_km") >= 0 for node in case["nodes"]))

                edge_ids = [edge["id"] for edge in case["edges"]]
                self.assertEqual(len(edge_ids), len(set(edge_ids)))
                for edge in case["edges"]:
                    self.assertIn(edge["from"], node_ids)
                    self.assertIn(edge["to"], node_ids)
                    self.assertNotEqual(edge["from"], edge["to"])
                    self.assertGreater(edge["distance_km"], 0)
                    self.assertEqual(set(PERIODS), set(edge["travel_minutes"]))
                    self.assertTrue(all(value > 0 for value in edge["travel_minutes"].values()))

                station_ids = [station["id"] for station in case["stations"]]
                self.assertEqual(len(station_ids), len(set(station_ids)))
                for station in case["stations"]:
                    self.assertIn(station["node_id"], node_ids)
                    self.assertIsInstance(station["available"], int)
                    self.assertIsInstance(station["target"], int)
                    self.assertIsInstance(station.get("name"), str)
                    self.assertIsInstance(station.get("kind"), str)
                available = sum(station["available"] for station in case["stations"])
                target = sum(station["target"] for station in case["stations"])
                initial = sum(truck["initial_load"] for truck in case["trucks"])
                self.assertEqual(target, available + initial)
                self.assertGreaterEqual(available + initial, 150)
                self.assertLessEqual(available + initial, 200)

                self.assertGreaterEqual(len(case["trucks"]), 2)
                self.assertLessEqual(len(case["trucks"]), 5)
                for truck in case["trucks"]:
                    self.assertIn(truck["start_node_id"], node_ids)
                    self.assertEqual(10, truck["capacity"])
                    self.assertEqual(0, truck["initial_load"])

                for event in case["events"]:
                    self.assertGreaterEqual(event["at_minute"], 0)
                    self.assertLess(event["at_minute"], case["deadline_minutes"])
                    self.assertTrue(event["edge_ids"])
                    self.assertEqual(len(event["edge_ids"]), len(set(event["edge_ids"])))
                    self.assertTrue(set(event["edge_ids"]).issubset(set(edge_ids)))

    def test_base_networks_are_connected_irregular_and_geographically_readable(self):
        for case_id, difficulty in BASE_CASES.items():
            with self.subTest(case_id=case_id):
                case = read_case(case_id)
                self.assertEqual(difficulty, case["difficulty"])
                self.assertEqual(1, len(undirected_components(case)))
                xs = [node["x_km"] for node in case["nodes"]]
                ys = [node["y_km"] for node in case["nodes"]]
                self.assertGreater(max(xs) - min(xs), 2.5)
                self.assertGreater(max(ys) - min(ys), 1.5)
                # Not a rigid grid: coordinates and block edge lengths must vary materially.
                self.assertGreater(len({round(node["x_km"], 3) for node in case["nodes"]}), len(case["nodes"]) // 3)
                lengths = sorted(round(edge["distance_km"], 2) for edge in case["edges"])
                self.assertGreater(len(set(lengths)), 5)
                self.assertGreaterEqual(len({station["kind"] for station in case["stations"]}), 5)
                varied_weights = [len(set(edge["travel_minutes"].values())) > 1 for edge in case["edges"]]
                self.assertGreater(sum(varied_weights) / len(varied_weights), 0.9)

    def test_demo_medium_is_visual_named_and_has_a_closable_major_traversed_road(self):
        case = read_case("medium_canal_bend_daytime")
        self.assertGreaterEqual(len(case["nodes"]), 20)
        self.assertLessEqual(len(case["nodes"]), 35)
        self.assertGreaterEqual(len(case["stations"]), 9)
        self.assertLessEqual(len(case["stations"]), 12)
        names = [station["name"] for station in case["stations"]]
        self.assertEqual(len(names), len(set(names)))
        self.assertTrue(all(len(name.split()) >= 2 for name in names))
        self.assertIn("geography", case)
        self.assertIn("waterway", case["geography"])

        closure = case["events"][0]
        self.assertEqual(2, len(closure["edge_ids"]))
        forward, backward = closure["edge_ids"]
        edges = {edge["id"]: edge for edge in case["edges"]}
        self.assertEqual(edges[forward]["to"], edges[backward]["from"])
        self.assertEqual(edges[forward]["from"], edges[backward]["to"])
        self.assertTrue(edges[forward].get("major"))
        self.assertEqual("arterial", edges[forward]["kind"])

        terminal = next(station for station in case["stations"] if station["id"] == "river_terminal")
        business = next(station for station in case["stations"] if station["id"] == "east_business")
        fastest = fastest_path_edges(case, terminal["node_id"], business["node_id"])
        self.assertIsNotNone(fastest)
        self.assertIn(forward, fastest)

    def test_stress_cases_encode_their_named_robustness_condition(self):
        disconnected = read_case("stress_disconnected_morning")
        self.assertGreater(len(undirected_components(disconnected)), 1)

        inaccessible = read_case("stress_inaccessible_deficit_daytime")
        starts = {truck["start_node_id"] for truck in inaccessible["trucks"]}
        reachable = set().union(*(directed_reachable(inaccessible, start) for start in starts))
        deficit_nodes = {
            station["node_id"]
            for station in inaccessible["stations"]
            if station["target"] > station["available"]
        }
        self.assertTrue(any(node not in reachable for node in deficit_nodes))

        simultaneous = read_case("stress_simultaneous_closures_evening")
        by_minute: dict[float, list[str]] = defaultdict(list)
        for event in simultaneous["events"]:
            by_minute[event["at_minute"]].extend(event["edge_ids"])
        self.assertTrue(any(len(edges) >= 4 for edges in by_minute.values()))

        mid_edge = read_case("stress_mid_edge_closure_morning")
        event = mid_edge["events"][0]
        source = next(station for station in mid_edge["stations"] if station["available"] > station["target"])
        sink = next(station for station in mid_edge["stations"] if station["target"] > station["available"])
        path = fastest_path_edges(mid_edge, source["node_id"], sink["node_id"])
        self.assertIsNotNone(path)
        first_edge = next(edge for edge in mid_edge["edges"] if edge["id"] == path[0])
        self.assertLess(event["at_minute"], first_edge["travel_minutes"]["morning"])
        self.assertNotIn(path[0], event["edge_ids"])

        full = read_case("stress_full_capacity_daytime")
        imbalances = [abs(s["available"] - s["target"]) for s in full["stations"] if s["available"] != s["target"]]
        self.assertTrue(imbalances)
        self.assertTrue(all(value % 10 == 0 for value in imbalances))

        large = read_case("stress_large_imbalance_evening")
        moved = sum(max(0, s["available"] - s["target"]) for s in large["stations"])
        self.assertGreaterEqual(moved, 45)

        congested = read_case("stress_severe_congestion_morning")
        ratios = [
            edge["travel_minutes"]["morning"] / edge["travel_minutes"]["night"]
            for edge in congested["edges"]
        ]
        self.assertGreaterEqual(max(ratios), 2.5)

        impossible = read_case("stress_impossible_deadline_daytime")
        self.assertLessEqual(impossible["deadline_minutes"], 2)
        self.assertTrue(any(s["available"] != s["target"] for s in impossible["stations"]))

        repeated = read_case("stress_repeated_replans_night")
        times = [event["at_minute"] for event in repeated["events"]]
        self.assertGreaterEqual(len(times), 3)
        self.assertEqual(sorted(times), times)
        self.assertGreater(len(set(times)), 2)

        zero = read_case("stress_zero_night")
        self.assertTrue(all(s["available"] == s["target"] for s in zero["stations"]))

    def test_generator_is_deterministic_and_matches_checked_in_files(self):
        from benchmarks import generate

        first = generate.build_cases()
        second = generate.build_cases()
        self.assertEqual(
            json.dumps(first, sort_keys=True, separators=(",", ":")),
            json.dumps(second, sort_keys=True, separators=(",", ":")),
        )
        for case_id in sorted(CORPUS_CASES):
            self.assertIn(case_id, first)
            self.assertEqual(first[case_id], read_case(case_id))


class RunnerUnitTest(unittest.TestCase):
    def mini_case(self) -> dict:
        def edge(edge_id, source, target):
            return {
                "id": edge_id,
                "from": source,
                "to": target,
                "distance_km": 1.0,
                "travel_minutes": {"morning": 2.0, "daytime": 2.0, "evening": 2.0, "night": 2.0},
            }

        return {
            "version": 2,
            "id": "unit_mini",
            "difficulty": "easy",
            "period": "morning",
            "deadline_minutes": 30,
            "seed": 1,
            "nodes": [
                {"id": "A", "x_km": 0, "y_km": 0},
                {"id": "B", "x_km": 1, "y_km": 0},
                {"id": "C", "x_km": 2, "y_km": 0},
                {"id": "D", "x_km": 3, "y_km": 0},
            ],
            "edges": [edge("AB", "A", "B"), edge("BC", "B", "C"), edge("CD", "C", "D")],
            "stations": [
                {"id": "home", "name": "Home pier", "kind": "residential", "node_id": "A", "available": 6, "target": 0},
                {"id": "campus", "name": "Campus gate", "kind": "university", "node_id": "D", "available": 0, "target": 6},
            ],
            "trucks": [{"id": "v0", "start_node_id": "A", "capacity": 10, "initial_load": 0}],
            "events": [],
        }

    def mini_trace(self) -> list[dict]:
        return [
            {"type": "service", "truck_id": "v0", "station_id": "home", "pickup": 6, "drop": 0, "minute": 0.0, "id": "svc-0"},
            {"type": "enter", "truck_id": "v0", "edge_id": "AB", "minute": 0.0},
            {"type": "exit", "truck_id": "v0", "edge_id": "AB", "minute": 2.0},
            {"type": "enter", "truck_id": "v0", "edge_id": "BC", "minute": 2.0},
            {"type": "exit", "truck_id": "v0", "edge_id": "BC", "minute": 4.0},
            {"type": "enter", "truck_id": "v0", "edge_id": "CD", "minute": 4.0},
            {"type": "exit", "truck_id": "v0", "edge_id": "CD", "minute": 6.0},
            {"type": "service", "truck_id": "v0", "station_id": "campus", "pickup": 0, "drop": 6, "minute": 6.0, "id": "svc-1"},
        ]

    def test_executed_v2_routes_attach_all_entered_edges_to_the_next_service(self):
        from benchmarks import runner

        case = self.mini_case()
        routes = runner.executed_v2_routes(case, self.mini_trace())
        self.assertEqual(1, len(routes))
        self.assertEqual("v0", routes[0]["truck_id"])
        self.assertEqual(2, len(routes[0]["stops"]))
        self.assertEqual({"station_id": "home", "pickup": 6, "drop": 0, "edge_ids": []}, routes[0]["stops"][0])
        self.assertEqual(["AB", "BC", "CD"], routes[0]["stops"][1]["edge_ids"])
        self.assertEqual(6, routes[0]["stops"][1]["drop"])

    def test_run_case_uses_simulator_validator_and_preserves_contract_shape(self):
        from benchmarks import runner

        case = self.mini_case()
        trace = self.mini_trace()
        seen = {}

        class FakeSimulation:
            def __init__(self, passed_case, algorithm="hill", seed=0, budget=60):
                seen["case"] = copy.deepcopy(passed_case)
                seen["algorithm"] = algorithm
                seen["seed"] = seed
                seen["budget"] = budget

            def run(self):
                return {
                    "trace": copy.deepcopy(trace),
                    "incidents": [{"latency_ms": 2.5}, {"latency_ms": 1.5}],
                    "inspector": {
                        "algorithm": "hill",
                        "latency_ms": 3.25,
                        "history": [
                            {"iteration": 0, "distance_km": 4.0, "makespan_minutes": 8.0, "accepted": True},
                            {"iteration": 1, "distance_km": 3.0, "makespan_minutes": 6.0, "accepted": True},
                        ],
                        "expanded": ["A", "B"],
                        "unassigned": 0,
                    },
                }

        def fake_validate(passed_case, passed_trace):
            seen["validate_trace"] = copy.deepcopy(passed_trace)
            return {
                "valid": True,
                "complete": True,
                "deadline_ok": True,
                "errors": [],
                "distance_km": 3.0,
                "makespan_minutes": 6.0,
                "remaining": 0,
                "inventory": {"home": 0, "campus": 6},
                "loads": {"v0": 0},
            }

        before = copy.deepcopy(case)
        with mock.patch.object(runner, "load_integration", return_value=(FakeSimulation, fake_validate)):
            result = runner.run_case(case, algorithm="hill", seed=7, budget=12)

        self.assertEqual(before, case)
        self.assertEqual(
            {"scenario_id", "algorithm", "seed", "metrics", "runtime_ms", "replan_ms", "convergence", "routes", "trace"},
            set(result),
        )
        self.assertEqual("unit_mini", result["scenario_id"])
        self.assertEqual("hill", result["algorithm"])
        self.assertEqual(7, result["seed"])
        self.assertEqual(4.0, result["replan_ms"])
        self.assertEqual(trace, result["trace"])
        self.assertEqual(trace, seen["validate_trace"])
        self.assertEqual(2, len(result["convergence"]))
        self.assertEqual(2, len(result["routes"][0]["stops"]))
        self.assertGreaterEqual(result["runtime_ms"], 0)

    def test_missing_peer_integration_is_explicit_not_a_synthetic_result(self):
        from benchmarks import runner

        with mock.patch.object(runner, "load_integration", side_effect=runner.IntegrationUnavailableError("missing peer modules")):
            with self.assertRaisesRegex(runner.IntegrationUnavailableError, "missing peer modules"):
                runner.run_case(self.mini_case())

    def test_export_writes_real_route_trace_allocation_time_summary_and_convergence_artifacts(self):
        from benchmarks import runner

        case = self.mini_case()
        trace = self.mini_trace()
        result = {
            "scenario_id": "unit_mini",
            "algorithm": "hill",
            "seed": 0,
            "metrics": {
                "valid": True,
                "complete": True,
                "deadline_ok": True,
                "errors": [],
                "distance_km": 3.0,
                "makespan_minutes": 6.0,
                "remaining": 0,
                "inventory": {"home": 0, "campus": 6},
                "loads": {"v0": 0},
            },
            "runtime_ms": 8.5,
            "replan_ms": 0.0,
            "convergence": [
                {"iteration": 0, "distance_km": 4.0, "makespan_minutes": 8.0, "accepted": True},
                {"iteration": 1, "distance_km": 3.0, "makespan_minutes": 6.0, "accepted": False},
            ],
            "routes": runner.executed_v2_routes(case, trace),
            "trace": trace,
        }
        with tempfile.TemporaryDirectory() as raw:
            out = Path(raw)
            manifest = runner.export_results([result], out, cases={"unit_mini": case})
            slug = "unit_mini.hill.seed0"
            expected = [
                out / "runs" / f"{slug}.json",
                out / "routes" / f"{slug}.routes.json",
                out / "traces" / f"{slug}.trace.json",
                out / "allocations" / f"{slug}.allocations.csv",
                out / "allocations" / f"{slug}.allocations.json",
                out / "times" / f"{slug}.times.csv",
                out / "convergence" / f"{slug}.svg",
                out / "summary.csv",
                out / "summary.json",
            ]
            for path in expected:
                self.assertTrue(path.exists(), str(path))
            self.assertIn("files", manifest)
            route_payload = json.loads((out / "routes" / f"{slug}.routes.json").read_text())
            self.assertEqual(["AB", "BC", "CD"], route_payload["routes"][0]["stops"][1]["edge_ids"])
            with (out / "summary.csv").open(newline="") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(1, len(rows))
            self.assertEqual("unit_mini", rows[0]["scenario_id"])
            self.assertEqual("True", rows[0]["valid"])
            self.assertEqual("3.0", rows[0]["distance_km"])
            times_text = (out / "times" / f"{slug}.times.csv").read_text()
            self.assertIn("traversal", times_text)
            self.assertIn("service", times_text)
            svg = (out / "convergence" / f"{slug}.svg").read_text()
            self.assertIn("<svg", svg)
            self.assertIn("distance", svg.lower())

    def test_cli_seed_parser_accepts_repeated_and_comma_separated_values(self):
        from benchmarks import runner

        args = runner.build_parser().parse_args(["--seed", "0,1", "--seed", "2"])
        self.assertEqual(["0,1", "2"], args.seed)

    def test_help_is_available_as_module_command(self):
        completed = subprocess.run(
            [sys.executable, "-m", "benchmarks.runner", "--help"],
            cwd=ROOT,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=20,
        )
        self.assertEqual(0, completed.returncode, completed.stderr)
        self.assertIn("--scenario", completed.stdout)
        self.assertIn("--zip", completed.stdout)
        self.assertIn("--out", completed.stdout)

    def test_standalone_zip_contains_scenarios_schemas_validator_and_manifest(self):
        from benchmarks import runner

        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            scenarios = root / "scenarios"
            schemas = root / "schemas"
            scenarios.mkdir()
            schemas.mkdir()
            case = self.mini_case()
            (scenarios / "unit_mini.json").write_text(json.dumps(case), encoding="utf-8")
            validator = root / "validator.py"
            validator.write_text('"""fixture validator"""\n', encoding="utf-8")
            (schemas / "input.schema.json").write_text('{"type":"object"}\n', encoding="utf-8")
            destination = root / "standalone.zip"
            manifest = runner.build_standalone_zip(
                destination,
                scenario_dir=scenarios,
                validator_path=validator,
                schema_dir=schemas,
            )
            self.assertTrue(destination.exists())
            self.assertEqual(1, manifest["scenario_count"])
            with zipfile.ZipFile(destination) as archive:
                names = set(archive.namelist())
            self.assertIn("switchyard_benchmarks/scenarios/unit_mini.json", names)
            self.assertIn("switchyard_benchmarks/validator.py", names)
            self.assertIn("switchyard_benchmarks/schemas/input.schema.json", names)
            self.assertIn("switchyard_benchmarks/manifest.json", names)

        with tempfile.TemporaryDirectory() as raw:
            with self.assertRaises(FileNotFoundError):
                runner.build_standalone_zip(Path(raw) / "x.zip", scenario_dir=Path(raw))


class IntegratedBenchmarkMatrixTest(unittest.TestCase):
    """Contract-level matrix activated only when peer simulation/validator are importable."""

    def setUp(self):
        try:
            from backend.simulation import Simulation  # noqa: F401
            from benchmarks.validator import validate  # noqa: F401
        except ImportError as error:
            self.skipTest(f"peer integration unavailable in this worktree: {error}")

    def test_all_feasible_and_stress_cases_through_real_integrated_modules(self):
        from benchmarks import runner

        expected_complete = set(BASE_CASES) | {
            "stress_simultaneous_closures_evening",
            "stress_mid_edge_closure_morning",
            "stress_full_capacity_daytime",
            "stress_large_imbalance_evening",
            "stress_severe_congestion_morning",
            "stress_impossible_deadline_daytime",
            "stress_repeated_replans_night",
            "stress_zero_night",
        }
        expected_incomplete = {
            "stress_disconnected_morning",
            "stress_inaccessible_deficit_daytime",
        }
        for case_id in sorted(CORPUS_CASES):
            with self.subTest(case_id=case_id):
                case = read_case(case_id)
                result = runner.run_case(case, algorithm="greedy", seed=0, budget=10)
                metrics = result["metrics"]
                self.assertTrue(metrics["valid"], metrics["errors"])
                if case_id in expected_complete:
                    self.assertTrue(metrics["complete"], metrics)
                if case_id in expected_incomplete:
                    self.assertFalse(metrics["complete"], metrics)
                if case_id == "stress_impossible_deadline_daytime":
                    self.assertFalse(metrics["deadline_ok"], metrics)
                elif case_id not in expected_incomplete:
                    self.assertTrue(metrics["deadline_ok"], metrics)
                if case_id == "stress_zero_night":
                    self.assertEqual(0.0, metrics["distance_km"])
                    self.assertEqual(0.0, metrics["makespan_minutes"])
                if case_id == "stress_mid_edge_closure_morning":
                    event = case["events"][0]
                    road_records = [row for row in result["trace"] if row["type"] == "road" and row["kind"] == "close"]
                    self.assertTrue(any(row["minute"] == event["at_minute"] and set(row["edge_ids"]) == set(event["edge_ids"]) for row in road_records))
                    self.assertTrue(trace_has_inflight_at(result["trace"], event["at_minute"]))
                if case_id == "stress_simultaneous_closures_evening":
                    road_records = [row for row in result["trace"] if row["type"] == "road" and row["kind"] == "close"]
                    self.assertGreaterEqual(sum(1 for row in road_records if row["minute"] == 5.0), 2)
                if case_id == "stress_repeated_replans_night":
                    road_records = [row for row in result["trace"] if row["type"] == "road" and row["kind"] == "close"]
                    self.assertGreaterEqual(len({row["minute"] for row in road_records}), 3)
                if case_id == "stress_full_capacity_daytime":
                    services = [row for row in result["trace"] if row["type"] == "service"]
                    self.assertTrue(any(row["pickup"] == 10 for row in services))

    def test_demo_medium_runs_every_advertised_algorithm(self):
        from benchmarks import runner

        case = read_case("medium_canal_bend_daytime")
        for algorithm in ("greedy", "hill", "anneal"):
            with self.subTest(algorithm=algorithm):
                result = runner.run_case(case, algorithm=algorithm, seed=0, budget=5)
                self.assertTrue(result["metrics"]["valid"], result["metrics"]["errors"])
                self.assertTrue(result["metrics"]["complete"], result["metrics"])
                self.assertEqual(case["id"], result["scenario_id"])
                self.assertTrue(result["routes"])


if __name__ == "__main__":
    unittest.main()
