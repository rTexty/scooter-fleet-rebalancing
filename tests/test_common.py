import copy
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

import scripts.common_benchmark as common


REPO_ROOT = Path(__file__).resolve().parents[1]


def edge(edge_id, source, target, distance_km, minutes):
    return {
        "id": edge_id,
        "from": source,
        "to": target,
        "distance_km": distance_km,
        "travel_minutes": {
            "morning": minutes,
            "daytime": minutes + 0.25,
            "evening": minutes + 0.5,
            "night": minutes - 0.25,
        },
    }


def tiny_case():
    """Five-node deterministic control with hand-calculated times and distances."""
    return {
        "version": 2,
        "id": "tiny_control",
        "difficulty": "edge",
        "period": "morning",
        "day_type": "weekday",
        "distance_model": "weighted_graph",
        "deadline_minutes": 20,
        "seed": 3,
        "nodes": [
            {"id": "A", "x_km": 0.0, "y_km": 0.0},
            {"id": "B", "x_km": 0.0, "y_km": 2.0},
            {"id": "X", "x_km": 1.0, "y_km": 0.0},
            {"id": "C", "x_km": 1.5, "y_km": 1.0},
            {"id": "D", "x_km": 2.5, "y_km": 0.0},
        ],
        "edges": [
            edge("A_X", "A", "X", 1.2, 2.0),
            edge("X_A", "X", "A", 1.2, 2.0),
            edge("X_D", "X", "D", 1.0, 2.0),
            edge("D_X", "D", "X", 1.0, 2.0),
            edge("X_C", "X", "C", 1.2, 3.0),
            edge("C_X", "C", "X", 1.2, 3.0),
            edge("C_D", "C", "D", 1.0, 3.0),
            edge("D_C", "D", "C", 1.0, 3.0),
            edge("B_D", "B", "D", 1.5, 3.0),
            edge("D_B", "D", "B", 1.5, 3.0),
        ],
        "stations": [
            {"id": "a", "node_id": "A", "kind": "residential", "available": 84, "target": 78},
            {"id": "b", "node_id": "B", "kind": "residential", "available": 66, "target": 60},
            {"id": "d", "node_id": "D", "kind": "transit", "available": 0, "target": 12},
        ],
        "trucks": [
            {"id": "v0", "start_node_id": "A", "capacity": 10, "initial_load": 0},
            {"id": "v1", "start_node_id": "B", "capacity": 10, "initial_load": 0},
        ],
        "events": [{"at_minute": 1, "edge_ids": ["X_D", "D_X"]}],
    }


def tiny_solution():
    return {
        "routes": [
            {
                "truck_id": "v0",
                "stops": [
                    {"station_id": "a", "pickup": 6, "drop": 0, "edge_ids": []},
                    {"station_id": "d", "pickup": 0, "drop": 6, "edge_ids": ["A_X", "X_C", "C_D"]},
                ],
            },
            {
                "truck_id": "v1",
                "stops": [
                    {"station_id": "b", "pickup": 6, "drop": 0, "edge_ids": []},
                    {"station_id": "d", "pickup": 0, "drop": 6, "edge_ids": ["B_D"]},
                ],
            },
        ]
    }


def tiny_external_result(**overrides):
    result = {
        "unmet_target": 0,
        "target_coverage": 1.0,
        "makespan_minutes": 8.0,
        "distance_km": 4.9,
        "vehicle_minutes": 11.0,
        "reroute_count": 0,
        "complete": True,
        "final_stock": {"a": 78, "b": 60, "d": 12},
        "routes": [],
    }
    result.update(overrides)
    return result


def runner_result(**metric_overrides):
    metrics = {
        "valid": True,
        "complete": True,
        "deadline_ok": True,
        "errors": [],
        "distance_km": 4.9,
        "makespan_minutes": 8.0,
        "remaining": 0,
        "inventory": {"a": 78, "b": 60, "d": 12},
        "loads": {"v0": 0, "v1": 0},
    }
    metrics.update(metric_overrides)
    return {
        "scenario_id": "tiny_control",
        "algorithm": "greedy",
        "seed": 0,
        "metrics": metrics,
        "runtime_ms": 1.5,
        "replan_ms": 0.2,
        "convergence": [],
        "routes": copy.deepcopy(tiny_solution()["routes"]),
        "trace": [],
    }


def test_provenance():
    return {
        "zip_path": "unit-test-controlled-input",
        "zip_sha256": "0" * 64,
        "evaluator_member": common.EVALUATOR_MEMBER,
        "evaluator_sha256": "0" * 64,
        "manifest_sha256": "0" * 64,
        "evaluator_origin": "unit test double; production uses only the operator-supplied zip member in memory",
    }


class StaticEvaluator:
    def __init__(self, result):
        self.result = copy.deepcopy(result)
        self.calls = 0

    def evaluate(self, case, solution):
        self.calls += 1
        return copy.deepcopy(self.result)


class ExecuteBenchmarkTests(unittest.TestCase):
    def run_execute(self, runner, evaluator, output, strategies=("greedy",)):
        case = tiny_case()
        return common.execute_benchmark(
            [case],
            list(strategies),
            [0],
            60,
            Path(output),
            runner,
            evaluator,
            test_provenance(),
            role={"available": True, "message": common.BENCHMARK_ROLE_AVAILABLE_MESSAGE},
        )

    def test_deterministic_tiny_case_writes_stats_and_explicit_routes(self):
        evaluator = StaticEvaluator(tiny_external_result())

        def runner(case, algorithm="hill", seed=0, budget=60):
            return runner_result()

        with tempfile.TemporaryDirectory() as folder:
            summary = self.run_execute(runner, evaluator, folder)
            row = summary["rows"][0]
            self.assertEqual("ok", row["status"])
            self.assertFalse(row["mismatch"])
            self.assertEqual([], row["mismatch_fields"])
            self.assertEqual(4.9, row["internal_distance_km"])
            self.assertEqual(4.9, row["external_distance_km"])
            self.assertEqual(8.0, row["external_makespan_minutes"])
            self.assertTrue(row["internal_complete"])
            self.assertTrue(row["external_complete"])

            self.assertTrue((Path(folder) / common.SUMMARY_CSV_NAME).is_file())
            self.assertTrue((Path(folder) / common.SUMMARY_JSON_NAME).is_file())
            self.assertTrue((Path(folder) / common.OPERATOR_MESSAGE_NAME).is_file())
            solution_path = Path(folder) / row["solution_file"]
            external_path = Path(folder) / row["external_file"]
            self.assertEqual(
                f"routes/tiny_control.greedy.seed0.solution.json", row["solution_file"]
            )
            self.assertEqual(
                f"external/tiny_control.greedy.seed0.external.json", row["external_file"]
            )
            written_solution = json.loads(solution_path.read_text())
            self.assertEqual(
                ["A_X", "X_C", "C_D"],
                written_solution["routes"][0]["stops"][1]["edge_ids"],
            )
            self.assertEqual([], written_solution["routes"][0]["stops"][0]["edge_ids"])
            self.assertTrue(external_path.is_file())

            with (Path(folder) / common.SUMMARY_CSV_NAME).open(newline="", encoding="utf-8") as stream:
                csv_rows = list(csv.DictReader(stream))
            self.assertEqual(1, len(csv_rows))
            self.assertEqual("4.9", csv_rows[0]["external_distance_km"])
            self.assertEqual("ok", csv_rows[0]["status"])

            operator = (Path(folder) / common.OPERATOR_MESSAGE_NAME).read_text(encoding="utf-8")
            self.assertIn(common.SUMMARY_CSV_NAME, operator)
            self.assertIn(common.SUMMARY_JSON_NAME, operator)
            self.assertIn("BENCHMARK_ROLE_AVAILABLE", operator)
            self.assertIn("No message was sent", operator)

    def test_metric_mismatch_is_detected(self):
        evaluator = StaticEvaluator(tiny_external_result())

        def runner(case, algorithm="hill", seed=0, budget=60):
            return runner_result(distance_km=4.8)

        with tempfile.TemporaryDirectory() as folder:
            summary = self.run_execute(runner, evaluator, folder)
            row = summary["rows"][0]
            self.assertEqual("mismatch", row["status"])
            self.assertTrue(row["mismatch"])
            self.assertIn("distance_km", row["mismatch_fields"])

    def test_incomplete_completion_is_reported_not_cleaned_up(self):
        external = tiny_external_result(
            unmet_target=6,
            target_coverage=0.96,
            complete=False,
            final_stock={"a": 78, "b": 60, "d": 6},
        )
        evaluator = StaticEvaluator(external)

        def runner(case, algorithm="hill", seed=0, budget=60):
            return runner_result(
                complete=False,
                remaining=6,
                inventory={"a": 78, "b": 60, "d": 6},
                loads={"v0": 6, "v1": 0},
            )

        with tempfile.TemporaryDirectory() as folder:
            summary = self.run_execute(runner, evaluator, folder)
            row = summary["rows"][0]
            self.assertEqual("incomplete", row["status"])
            self.assertFalse(row["mismatch"])
            self.assertFalse(row["internal_complete"])
            self.assertFalse(row["external_complete"])
            self.assertEqual(6, row["internal_remaining"])
            self.assertEqual(6, row["external_unmet_target"])

    def test_route_export_requires_explicit_edge_ids_on_every_stop(self):
        evaluator = StaticEvaluator(tiny_external_result())

        def runner(case, algorithm="hill", seed=0, budget=60):
            result = runner_result()
            del result["routes"][0]["stops"][1]["edge_ids"]
            return result

        with tempfile.TemporaryDirectory() as folder:
            summary = self.run_execute(runner, evaluator, folder)
            row = summary["rows"][0]
            self.assertEqual("route_export_error", row["status"])
            self.assertEqual(0, evaluator.calls)
            self.assertIsNone(row["external_distance_km"])
            self.assertEqual("", row["solution_file"])
            with (Path(folder) / common.SUMMARY_CSV_NAME).open(newline="", encoding="utf-8") as stream:
                csv_row = list(csv.DictReader(stream))[0]
            self.assertEqual("", csv_row["external_distance_km"])
            self.assertNotEqual("0", csv_row["external_distance_km"])

    def test_runner_inputs_are_deep_copies_so_state_does_not_accumulate(self):
        evaluator = StaticEvaluator(tiny_external_result())
        node_counts = []

        def mutating_runner(case, algorithm="hill", seed=0, budget=60):
            node_counts.append(len(case["nodes"]))
            case["nodes"].clear()
            return runner_result()

        case = tiny_case()
        with tempfile.TemporaryDirectory() as folder:
            summary = common.execute_benchmark(
                [case],
                ["greedy", "hill"],
                [0],
                60,
                Path(folder),
                mutating_runner,
                evaluator,
                test_provenance(),
                role={"available": True, "message": common.BENCHMARK_ROLE_AVAILABLE_MESSAGE},
            )
        self.assertEqual([5, 5], node_counts)
        self.assertEqual(5, len(case["nodes"]))
        self.assertEqual(2, len(summary["rows"]))


class ExternalArchiveTests(unittest.TestCase):
    def make_zip(self, folder, manifest_file="cases/tiny.json", correct_hash=True):
        archive_path = Path(folder) / "fixture.zip"
        case = tiny_case()
        case_bytes = json.dumps(case).encode("utf-8")
        digest = hashlib.sha256(case_bytes).hexdigest()
        if not correct_hash:
            digest = "0" * 64
        manifest = {
            "version": 2,
            "total_cases": 1,
            "cases": [
                {
                    "id": "tiny_control",
                    "file": manifest_file,
                    "sha256": digest,
                    "difficulty": "edge",
                    "period": "morning",
                }
            ],
        }
        with zipfile.ZipFile(archive_path, "w") as zf:
            zf.writestr("benchmarks_v2/manifest.json", json.dumps(manifest))
            zf.writestr("benchmarks_v2/benchmark.py", "def evaluate(case, solution):\n    return {}\n")
            zf.writestr("benchmarks_v2/cases/tiny.json", case_bytes)
        return archive_path, case

    def test_archive_reads_manifest_case_without_extraction(self):
        with tempfile.TemporaryDirectory() as folder:
            archive_path, expected = self.make_zip(folder)
            with common.ExternalArchive(archive_path) as archive:
                self.assertEqual(["tiny_control"], archive.case_ids())
                self.assertEqual(expected, archive.read_case("tiny_control"))
                self.assertEqual(64, len(archive.evaluator_sha256))
                self.assertEqual(64, len(archive.manifest_sha256))

    def test_archive_rejects_manifest_path_traversal(self):
        with tempfile.TemporaryDirectory() as folder:
            archive_path, _ = self.make_zip(folder, manifest_file="../tiny.json")
            with self.assertRaises(ValueError):
                common.ExternalArchive(archive_path)

    def test_archive_rejects_case_hash_mismatch(self):
        with tempfile.TemporaryDirectory() as folder:
            archive_path, _ = self.make_zip(folder, correct_hash=False)
            with self.assertRaises(ValueError):
                common.ExternalArchive(archive_path)

    def test_archive_rejects_windows_drive_member_names(self):
        with tempfile.TemporaryDirectory() as folder:
            archive_path, _ = self.make_zip(folder)
            with zipfile.ZipFile(archive_path, "a") as zf:
                zf.writestr("C:/evil.txt", "not extracted")
            with self.assertRaises(ValueError):
                common.ExternalArchive(archive_path)


@unittest.skipUnless(common.DEFAULT_ZIP.exists(), "operator-supplied benchmarks_v2.zip is not present")
class SuppliedExternalEvaluatorTests(unittest.TestCase):
    def test_original_evaluator_replays_deterministic_tiny_case(self):
        with common.ExternalArchive(common.DEFAULT_ZIP) as archive:
            self.assertEqual(1000, archive.manifest["total_cases"])
            evaluator = archive.evaluator()
            result = evaluator.evaluate(tiny_case(), tiny_solution())
        self.assertTrue(result["complete"])
        self.assertEqual(0, result["unmet_target"])
        self.assertAlmostEqual(4.9, result["distance_km"])
        self.assertAlmostEqual(8.0, result["makespan_minutes"])
        self.assertAlmostEqual(11.0, result["vehicle_minutes"])
        self.assertEqual({"a": 78, "b": 60, "d": 12}, result["final_stock"])

    def test_original_evaluator_results_do_not_share_mutable_output(self):
        with common.ExternalArchive(common.DEFAULT_ZIP) as archive:
            evaluator = archive.evaluator()
            first = evaluator.evaluate(tiny_case(), tiny_solution())
            first["distance_km"] = 999.0
            first["routes"].append({"truck_id": "forged"})
            second = evaluator.evaluate(tiny_case(), tiny_solution())
        self.assertAlmostEqual(4.9, second["distance_km"])
        self.assertEqual(2, len(second["routes"]))

    def test_end_to_end_tiny_row_uses_original_evaluator_and_explicit_edges(self):
        def runner(case, algorithm="hill", seed=0, budget=60):
            return runner_result()

        with common.ExternalArchive(common.DEFAULT_ZIP) as archive:
            evaluator = archive.evaluator()
            provenance = archive.provenance()
        with tempfile.TemporaryDirectory() as folder:
            summary = common.execute_benchmark(
                [tiny_case()],
                ["greedy"],
                [0],
                60,
                Path(folder),
                runner,
                evaluator,
                provenance,
                role={"available": True, "message": common.BENCHMARK_ROLE_AVAILABLE_MESSAGE},
            )
            row = summary["rows"][0]
            self.assertEqual("ok", row["status"])
            self.assertFalse(row["mismatch"])
            external = json.loads((Path(folder) / row["external_file"]).read_text(encoding="utf-8"))
            self.assertEqual(["A_X", "X_C", "C_D"], external["routes"][0]["edge_ids"])
            self.assertEqual(2, external["routes"][0]["traversals"][1]["depart_minute"])

    def test_unavailable_cli_preserves_requested_selection_without_fake_rows(self):
        with tempfile.TemporaryDirectory() as folder:
            isolated = Path(folder) / "scripts" / "common_benchmark.py"
            isolated.parent.mkdir()
            isolated.write_bytes((REPO_ROOT / "scripts" / isolated.name).read_bytes())
            completed = subprocess.run(
                [sys.executable, "-I", str(isolated), "--cases", "easy_daytime_s11",
                 "--strategies", "greedy", "--out", folder],
                cwd=folder,
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(2, completed.returncode, completed.stderr)
            self.assertIn("BENCHMARK_ROLE_UNAVAILABLE", completed.stderr)
            summary = json.loads((Path(folder) / common.SUMMARY_JSON_NAME).read_text(encoding="utf-8"))
            self.assertEqual(["easy_daytime_s11"], summary["selection"]["case_ids"])
            self.assertEqual([], summary["rows"])


class RepositoryHarnessTests(unittest.TestCase):
    def test_runner_loader_adds_repo_root_for_absolute_peer_imports(self):
        root = str(common.REPO_ROOT)
        original_path = list(sys.path)
        try:
            sys.path[:] = [entry for entry in sys.path if entry != root]
            module = mock.Mock(run_case=lambda *args, **kwargs: {})
            with mock.patch.object(common.importlib, "import_module", return_value=module):
                runner, detail = common.load_internal_runner()
            self.assertIsNotNone(runner)
            self.assertEqual("", detail)
            self.assertIn(root, sys.path)
        finally:
            sys.path[:] = original_path

    def test_cli_help_exposes_case_strategy_and_full_suite_selection(self):
        completed = subprocess.run(
            [sys.executable, "scripts/common_benchmark.py", "--help"],
            cwd=REPO_ROOT,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(0, completed.returncode, completed.stderr)
        self.assertIn("--cases", completed.stdout)
        self.assertIn("--all", completed.stdout)
        self.assertIn("--strategies", completed.stdout)

    def test_root_test_script_uses_standard_unittest_discovery(self):
        script = (REPO_ROOT / "scripts/test.sh").read_text(encoding="utf-8")
        self.assertIn("python3 -m unittest discover -s tests", script)

    def test_gitlab_ci_invokes_root_test_script(self):
        ci = (REPO_ROOT / ".gitlab-ci.yml").read_text(encoding="utf-8")
        self.assertIn("scripts/test.sh", ci)


if __name__ == "__main__":
    unittest.main()
