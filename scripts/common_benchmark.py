#!/usr/bin/env python3
"""Offline adapter between the Switchyard runner and the supplied v2 evaluator."""

from __future__ import annotations

import argparse
import ast
import copy
import csv
from datetime import datetime, timezone
import hashlib
import importlib
import json
import math
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import sys
from types import ModuleType
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple
import zipfile


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ZIP = Path.home() / "Downloads" / "AyuGram Desktop" / "benchmarks_v2.zip"
ARCHIVE_ROOT = "benchmarks_v2"
EVALUATOR_MEMBER = f"{ARCHIVE_ROOT}/benchmark.py"
MANIFEST_MEMBER = f"{ARCHIVE_ROOT}/manifest.json"

SUMMARY_CSV_NAME = "common-benchmark-summary.csv"
SUMMARY_JSON_NAME = "common-benchmark-summary.json"
OPERATOR_MESSAGE_NAME = "OPERATOR_MESSAGE.txt"
ROUTES_DIRECTORY = "routes"
EXTERNAL_DIRECTORY = "external"

BENCHMARK_ROLE_AVAILABLE_MESSAGE = (
    "BENCHMARK_ROLE_AVAILABLE: benchmarks.runner.run_case import succeeded"
)
BENCHMARK_ROLE_UNAVAILABLE_MESSAGE = (
    "BENCHMARK_ROLE_UNAVAILABLE: benchmarks.runner.run_case import failed; "
    "the internal engine tournament is deferred to the lead"
)

STRATEGIES = ("greedy", "hill", "anneal")
CSV_FIELDS = [
    "case_id",
    "difficulty",
    "period",
    "strategy",
    "seed",
    "budget",
    "status",
    "mismatch",
    "mismatch_fields",
    "internal_valid",
    "internal_complete",
    "internal_deadline_ok",
    "internal_distance_km",
    "internal_makespan_minutes",
    "internal_remaining",
    "internal_errors",
    "external_complete",
    "external_unmet_target",
    "external_target_coverage",
    "external_distance_km",
    "external_makespan_minutes",
    "external_vehicle_minutes",
    "external_reroute_count",
    "runtime_ms",
    "replan_ms",
    "error",
    "solution_file",
    "external_file",
]

SAFE_EVALUATOR_IMPORTS = frozenset(
    {
        "argparse",
        "collections",
        "csv",
        "functools",
        "heapq",
        "json",
        "math",
        "pathlib",
        "time",
    }
)


class ArchiveError(ValueError):
    """Raised when the operator-supplied archive is absent or unsafe."""


class RouteExportError(ValueError):
    """Raised when the internal runner does not export executable explicit routes."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_archive_member(member: str) -> bool:
    if not member or "\\" in member or PureWindowsPath(member).drive:
        return False
    pure = PurePosixPath(member)
    return not pure.is_absolute() and ".." not in pure.parts and all(pure.parts)


def validate_evaluator_source(source: bytes) -> None:
    try:
        tree = ast.parse(source, filename=EVALUATOR_MEMBER)
    except SyntaxError as exc:
        raise ArchiveError(f"evaluator source is not valid Python: {exc}") from exc
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [alias.name.split(".", 1)[0] for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [(node.module or "").split(".", 1)[0]]
        else:
            continue
        for name in names:
            if name not in SAFE_EVALUATOR_IMPORTS:
                raise ArchiveError(
                    f"evaluator import {name!r} is outside the offline stdlib allowlist"
                )


class ExternalEvaluator:
    """Fresh in-memory evaluator instances compiled from the trusted archive."""

    def __init__(self, source: bytes, source_sha256: str):
        validate_evaluator_source(source)
        self.source = source
        self.source_sha256 = source_sha256

    def evaluate(self, case: Mapping[str, Any], solution: Mapping[str, Any]) -> Dict[str, Any]:
        module = ModuleType("switchyard_fresh_external_evaluator")
        module.__file__ = f"{EVALUATOR_MEMBER} (read in memory; not extracted)"
        exec(compile(self.source, module.__file__, "exec"), module.__dict__)
        evaluate = module.__dict__.get("evaluate")
        if not callable(evaluate):
            raise ArchiveError("evaluator member does not define callable evaluate(case, solution)")
        return copy.deepcopy(evaluate(copy.deepcopy(case), copy.deepcopy(solution)))


class ExternalArchive:
    """Read-only verified access to the operator-supplied benchmarks_v2.zip."""

    def __init__(self, path: Path, expected_sha256: Optional[str] = None):
        self.path = Path(path).expanduser()
        if not self.path.is_file():
            raise ArchiveError(f"benchmark archive not found: {self.path}")
        self.zip_sha256 = sha256_file(self.path)
        if expected_sha256 and self.zip_sha256.lower() != expected_sha256.lower():
            raise ArchiveError(
                "benchmark archive sha256 mismatch: "
                f"expected {expected_sha256}, got {self.zip_sha256}"
            )
        try:
            self._zip = zipfile.ZipFile(self.path)
        except zipfile.BadZipFile as exc:
            raise ArchiveError(f"benchmark archive is not a readable zip: {exc}") from exc
        try:
            bad_member = self._zip.testzip()
            if bad_member:
                raise ArchiveError(f"benchmark archive CRC failed at {bad_member}")
            unsafe = [name for name in self._zip.namelist() if not safe_archive_member(name)]
            if unsafe:
                raise ArchiveError(f"benchmark archive contains unsafe member names: {unsafe[:3]}")
            self.evaluator_source = self._read_member(EVALUATOR_MEMBER)
            self.evaluator_sha256 = sha256_bytes(self.evaluator_source)
            validate_evaluator_source(self.evaluator_source)
            manifest_bytes = self._read_member(MANIFEST_MEMBER)
            self.manifest_sha256 = sha256_bytes(manifest_bytes)
            self.manifest = json.loads(manifest_bytes.decode("utf-8"))
            self._entries = self._parse_manifest()
        except Exception:
            self._zip.close()
            raise

    def __enter__(self) -> "ExternalArchive":
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        self.close()

    def close(self) -> None:
        self._zip.close()

    def _read_member(self, member: str) -> bytes:
        try:
            return self._zip.read(member)
        except KeyError as exc:
            raise ArchiveError(f"benchmark archive is missing required member {member}") from exc

    def _parse_manifest(self) -> Dict[str, Dict[str, Any]]:
        cases = self.manifest.get("cases")
        if not isinstance(cases, list):
            raise ArchiveError("benchmark manifest does not contain a cases list")
        entries: Dict[str, Dict[str, Any]] = {}
        for index, entry in enumerate(cases):
            if not isinstance(entry, dict):
                raise ArchiveError(f"manifest case {index} is not an object")
            case_id = entry.get("id")
            member = entry.get("file")
            digest = entry.get("sha256")
            if not isinstance(case_id, str) or not case_id:
                raise ArchiveError(f"manifest case {index} has no valid id")
            if case_id in entries:
                raise ArchiveError(f"manifest repeats case id {case_id}")
            if not isinstance(member, str) or not member.startswith("cases/") or not member.endswith(".json"):
                raise ArchiveError(f"manifest case {case_id} has invalid member path {member!r}")
            if not safe_archive_member(member):
                raise ArchiveError(f"manifest case {case_id} has unsafe member path {member!r}")
            if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
                raise ArchiveError(f"manifest case {case_id} has invalid sha256")
            archive_member = f"{ARCHIVE_ROOT}/{member}"
            data = self._read_member(archive_member)
            actual = sha256_bytes(data)
            if actual.lower() != digest.lower():
                raise ArchiveError(
                    f"manifest case {case_id} sha256 mismatch: expected {digest}, got {actual}"
                )
            copied = dict(entry)
            copied["archive_member"] = archive_member
            entries[case_id] = copied
        return entries

    def case_ids(self) -> List[str]:
        return sorted(self._entries)

    def case_entry(self, case_id: str) -> Dict[str, Any]:
        try:
            return dict(self._entries[case_id])
        except KeyError as exc:
            raise ArchiveError(f"unknown case id in benchmark manifest: {case_id}") from exc

    def read_case(self, case_id: str) -> Dict[str, Any]:
        entry = self.case_entry(case_id)
        data = self._read_member(entry["archive_member"])
        if sha256_bytes(data).lower() != entry["sha256"].lower():
            raise ArchiveError(f"case {case_id} no longer matches its manifest sha256")
        try:
            case = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ArchiveError(f"case {case_id} is not valid JSON: {exc}") from exc
        if not isinstance(case, dict):
            raise ArchiveError(f"case {case_id} is not a JSON object")
        return case

    def evaluator(self) -> ExternalEvaluator:
        return ExternalEvaluator(self.evaluator_source, self.evaluator_sha256)

    def provenance(self) -> Dict[str, Any]:
        return {
            "zip_path": str(self.path),
            "zip_sha256": self.zip_sha256,
            "zip_size_bytes": self.path.stat().st_size,
            "evaluator_member": EVALUATOR_MEMBER,
            "evaluator_sha256": self.evaluator_sha256,
            "manifest_member": MANIFEST_MEMBER,
            "manifest_sha256": self.manifest_sha256,
            "manifest_total_cases": self.manifest.get("total_cases"),
            "evaluator_origin": (
                "Original team's benchmark.py, read directly from the trusted operator-supplied "
                "zip and executed in memory; it is not extracted, vendored, or redistributed."
            ),
            "evaluator_capabilities": [
                "validates official v2 weighted-graph case constraints",
                "replays per-van stop sequences in time order",
                "checks supplied explicit edge_ids for connectivity, closure state, deadline, capacity, and stock",
                "reports unmet target, target coverage, makespan minutes, distance km, vehicle minutes, reroute count, completion, final stock, traversals, visits, and unserved stops",
            ],
        }


def load_internal_runner() -> Tuple[Optional[Callable[..., Dict[str, Any]]], str]:
    root = str(REPO_ROOT)
    if root not in sys.path:
        sys.path.insert(0, root)
    try:
        module = importlib.import_module("benchmarks.runner")
        runner = getattr(module, "run_case")
        if not callable(runner):
            raise AttributeError("benchmarks.runner.run_case is not callable")
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"
    return runner, ""


def runner_role(runner: Optional[Callable[..., Dict[str, Any]]], detail: str) -> Dict[str, Any]:
    if runner is not None:
        return {"available": True, "message": BENCHMARK_ROLE_AVAILABLE_MESSAGE, "detail": ""}
    message = BENCHMARK_ROLE_UNAVAILABLE_MESSAGE
    if detail:
        message = f"{message}; {detail}"
    return {"available": False, "message": message, "detail": detail}


def _quantity(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise RouteExportError(f"{label} must be a nonnegative integer")
    return value


def export_explicit_solution(routes: Any) -> Dict[str, Any]:
    if not isinstance(routes, list):
        raise RouteExportError("runner routes must be a list")
    exported = []
    for route_index, route in enumerate(routes):
        if not isinstance(route, dict):
            raise RouteExportError(f"routes[{route_index}] must be an object")
        truck_id = route.get("truck_id")
        stops = route.get("stops")
        if not isinstance(truck_id, str) or not truck_id:
            raise RouteExportError(f"routes[{route_index}].truck_id must be a nonempty string")
        if not isinstance(stops, list):
            raise RouteExportError(f"routes[{route_index}].stops must be a list")
        exported_stops = []
        for stop_index, stop in enumerate(stops):
            label = f"routes[{route_index}].stops[{stop_index}]"
            if not isinstance(stop, dict):
                raise RouteExportError(f"{label} must be an object")
            station_id = stop.get("station_id")
            if not isinstance(station_id, str) or not station_id:
                raise RouteExportError(f"{label}.station_id must be a nonempty string")
            if "edge_ids" not in stop:
                raise RouteExportError(
                    f"{label}.edge_ids is required; implicit evaluator routing is not accepted"
                )
            edge_ids = stop["edge_ids"]
            if not isinstance(edge_ids, list) or any(not isinstance(edge, str) for edge in edge_ids):
                raise RouteExportError(f"{label}.edge_ids must be a list of strings")
            exported_stops.append(
                {
                    "station_id": station_id,
                    "pickup": _quantity(stop.get("pickup", 0), f"{label}.pickup"),
                    "drop": _quantity(stop.get("drop", 0), f"{label}.drop"),
                    "edge_ids": list(edge_ids),
                }
            )
        exported.append({"truck_id": truck_id, "stops": exported_stops})
    return {"routes": exported}


def finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def close_number(left: Any, right: Any, tolerance: float = 1e-6) -> bool:
    return finite_number(left) and finite_number(right) and abs(float(left) - float(right)) <= tolerance


def compare_inventory(internal: Any, external: Any) -> bool:
    if not isinstance(internal, dict) or not isinstance(external, dict):
        return False
    if set(internal) != set(external):
        return False
    return all(close_number(internal[key], external[key], tolerance=0.0) for key in internal)


def compare_metrics(internal: Mapping[str, Any], external: Mapping[str, Any]) -> List[str]:
    mismatches = []
    if not close_number(internal.get("distance_km"), external.get("distance_km")):
        mismatches.append("distance_km")
    if not close_number(internal.get("makespan_minutes"), external.get("makespan_minutes")):
        mismatches.append("makespan_minutes")
    if internal.get("complete") != external.get("complete"):
        mismatches.append("complete")
    if not close_number(internal.get("remaining"), external.get("unmet_target"), tolerance=0.0):
        mismatches.append("remaining")
    if not compare_inventory(internal.get("inventory"), external.get("final_stock")):
        mismatches.append("inventory")
    return mismatches


def require_runner_output(output: Any) -> Tuple[Mapping[str, Any], Any]:
    if not isinstance(output, dict):
        raise ValueError("runner output must be an object")
    metrics = output.get("metrics")
    if not isinstance(metrics, dict):
        raise ValueError("runner output metrics must be an object")
    required_metrics = (
        "valid",
        "complete",
        "deadline_ok",
        "errors",
        "distance_km",
        "makespan_minutes",
        "remaining",
        "inventory",
        "loads",
    )
    missing = [key for key in required_metrics if key not in metrics]
    if missing:
        raise ValueError(f"runner output metrics missing keys: {', '.join(missing)}")
    if "routes" not in output:
        raise ValueError("runner output missing routes")
    if "runtime_ms" not in output:
        raise ValueError("runner output missing runtime_ms")
    if "replan_ms" not in output:
        raise ValueError("runner output missing replan_ms")
    return metrics, output["routes"]


def artifact_token(value: Any) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", str(value))


def artifact_stem(case_id: str, strategy: str, seed: int) -> str:
    return f"{artifact_token(case_id)}.{artifact_token(strategy)}.seed{seed}"


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def csv_cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return f"{value:.12g}"
    if isinstance(value, (list, tuple)):
        return "|".join(str(item) for item in value)
    return str(value)


def write_summary_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: csv_cell(row.get(key)) for key in CSV_FIELDS})


def write_operator_message(path: Path, summary: Mapping[str, Any]) -> None:
    artifact_names = summary["artifact_names"]
    content = f"""Switchyard common benchmark operator handoff
{summary['benchmark_role']['message']}

No message was sent by this benchmark adapter. This file is a local handoff note only.

Exact local artifact names:
- {artifact_names['summary_csv']}: CSV statistics, one row per case/strategy/seed
- {artifact_names['summary_json']}: machine-readable summary, provenance, rows, and artifact names
- routes/<case_id>.<strategy>.seed<seed>.solution.json: exported executed explicit-edge route input
- external/<case_id>.<strategy>.seed<seed>.external.json: successful original-evaluator output
- external/<case_id>.<strategy>.seed<seed>.external-error.json: original-evaluator error detail when evaluation fails
- {artifact_names['operator_message']}: this operator handoff file

Benchmark-role availability is the machine-readable line beginning with BENCHMARK_ROLE_ above.
Final human submission remains outside this adapter: the Telegram allocation PDF and the Moodle TeamName.PDF required by docs/requirements.md are neither created nor sent here.
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def write_summary_artifacts(output_dir: Path, summary: Mapping[str, Any]) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    write_summary_csv(output_dir / SUMMARY_CSV_NAME, summary["rows"])
    write_json(output_dir / SUMMARY_JSON_NAME, summary)
    write_operator_message(output_dir / OPERATOR_MESSAGE_NAME, summary)


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def make_summary(
    rows: List[Dict[str, Any]],
    cases: Sequence[Mapping[str, Any]],
    strategies: Sequence[str],
    seeds: Sequence[int],
    budget: float,
    provenance: Mapping[str, Any],
    role: Mapping[str, Any],
) -> Dict[str, Any]:
    return {
        "schema": "switchyard.common_benchmark/v1",
        "generated_at": utc_timestamp(),
        "benchmark_role": copy.deepcopy(dict(role)),
        "provenance": copy.deepcopy(dict(provenance)),
        "selection": {
            "case_ids": [case.get("id") for case in cases],
            "strategies": list(strategies),
            "seeds": list(seeds),
            "budget": budget,
        },
        "artifact_names": {
            "summary_csv": SUMMARY_CSV_NAME,
            "summary_json": SUMMARY_JSON_NAME,
            "operator_message": OPERATOR_MESSAGE_NAME,
            "routes_directory": ROUTES_DIRECTORY,
            "external_directory": EXTERNAL_DIRECTORY,
        },
        "rows": rows,
    }


def base_row(case: Mapping[str, Any], strategy: str, seed: int, budget: float) -> Dict[str, Any]:
    return {
        "case_id": case.get("id"),
        "difficulty": case.get("difficulty"),
        "period": case.get("period"),
        "strategy": strategy,
        "seed": seed,
        "budget": budget,
        "status": "not_run",
        "mismatch": None,
        "mismatch_fields": [],
        "internal_valid": None,
        "internal_complete": None,
        "internal_deadline_ok": None,
        "internal_distance_km": None,
        "internal_makespan_minutes": None,
        "internal_remaining": None,
        "internal_errors": [],
        "external_complete": None,
        "external_unmet_target": None,
        "external_target_coverage": None,
        "external_distance_km": None,
        "external_makespan_minutes": None,
        "external_vehicle_minutes": None,
        "external_reroute_count": None,
        "runtime_ms": None,
        "replan_ms": None,
        "error": None,
        "solution_file": "",
        "external_file": "",
    }


def populate_internal_row(row: Dict[str, Any], metrics: Mapping[str, Any], output: Mapping[str, Any]) -> None:
    row.update(
        internal_valid=metrics.get("valid"),
        internal_complete=metrics.get("complete"),
        internal_deadline_ok=metrics.get("deadline_ok"),
        internal_distance_km=metrics.get("distance_km"),
        internal_makespan_minutes=metrics.get("makespan_minutes"),
        internal_remaining=metrics.get("remaining"),
        internal_errors=list(metrics.get("errors", [])),
        runtime_ms=output.get("runtime_ms"),
        replan_ms=output.get("replan_ms"),
    )


def populate_external_row(row: Dict[str, Any], external: Mapping[str, Any]) -> None:
    row.update(
        external_complete=external.get("complete"),
        external_unmet_target=external.get("unmet_target"),
        external_target_coverage=external.get("target_coverage"),
        external_distance_km=external.get("distance_km"),
        external_makespan_minutes=external.get("makespan_minutes"),
        external_vehicle_minutes=external.get("vehicle_minutes"),
        external_reroute_count=external.get("reroute_count"),
    )


def execute_benchmark(
    cases: Sequence[Mapping[str, Any]],
    strategies: Sequence[str],
    seeds: Sequence[int],
    budget: float,
    output_dir: Path,
    runner: Callable[..., Dict[str, Any]],
    evaluator: Any,
    provenance: Mapping[str, Any],
    role: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    if not cases:
        raise ValueError("at least one case is required")
    if not strategies:
        raise ValueError("at least one strategy is required")
    if not seeds:
        raise ValueError("at least one seed is required")
    case_ids = [case.get("id") for case in cases]
    if any(not isinstance(case_id, str) or not case_id for case_id in case_ids):
        raise ValueError("every benchmark case must have a nonempty string id")
    if len(set(case_ids)) != len(case_ids):
        raise ValueError("selected case IDs must be unique")
    output_dir = Path(output_dir)
    role = role or {"available": True, "message": BENCHMARK_ROLE_AVAILABLE_MESSAGE, "detail": ""}
    rows: List[Dict[str, Any]] = []

    for case in cases:
        for strategy in strategies:
            for seed in seeds:
                row = base_row(case, strategy, seed, budget)
                stem = artifact_stem(str(case["id"]), strategy, seed)
                try:
                    output = runner(copy.deepcopy(case), algorithm=strategy, seed=seed, budget=budget)
                    metrics, routes = require_runner_output(output)
                    populate_internal_row(row, metrics, output)
                except Exception as exc:
                    row["status"] = "internal_error"
                    row["error"] = f"{type(exc).__name__}: {exc}"
                    rows.append(row)
                    continue

                try:
                    solution = export_explicit_solution(routes)
                except Exception as exc:
                    row["status"] = "route_export_error"
                    row["error"] = f"{type(exc).__name__}: {exc}"
                    rows.append(row)
                    continue

                solution_relative = f"{ROUTES_DIRECTORY}/{stem}.solution.json"
                write_json(output_dir / solution_relative, solution)
                row["solution_file"] = solution_relative

                try:
                    external = evaluator.evaluate(copy.deepcopy(case), copy.deepcopy(solution))
                except Exception as exc:
                    row["status"] = "external_error"
                    row["error"] = f"{type(exc).__name__}: {exc}"
                    error_relative = f"{EXTERNAL_DIRECTORY}/{stem}.external-error.json"
                    write_json(
                        output_dir / error_relative,
                        {
                            "case_id": case["id"],
                            "strategy": strategy,
                            "seed": seed,
                            "error": row["error"],
                            "solution_file": solution_relative,
                        },
                    )
                    row["external_file"] = error_relative
                    rows.append(row)
                    continue

                external_relative = f"{EXTERNAL_DIRECTORY}/{stem}.external.json"
                write_json(output_dir / external_relative, external)
                row["external_file"] = external_relative
                populate_external_row(row, external)
                mismatches = compare_metrics(metrics, external)
                row["mismatch_fields"] = mismatches
                row["mismatch"] = bool(mismatches)
                if mismatches:
                    row["status"] = "mismatch"
                elif row["internal_valid"] is not True:
                    row["status"] = "internal_invalid"
                elif not (
                    row["internal_complete"] is True
                    and row["external_complete"] is True
                    and row["internal_deadline_ok"] is True
                ):
                    row["status"] = "incomplete"
                else:
                    row["status"] = "ok"
                rows.append(row)

    summary = make_summary(rows, cases, strategies, seeds, budget, provenance, role)
    write_summary_artifacts(output_dir, summary)
    return summary


def expand_case_ids(values: Iterable[str]) -> List[str]:
    result = []
    for value in values:
        for item in value.split(","):
            item = item.strip()
            if item:
                result.append(item)
    return result


def read_local_case(path: Path) -> Dict[str, Any]:
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read case JSON {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"case JSON {path} is not an object")
    return value


def select_cases(
    archive: ExternalArchive,
    use_all: bool,
    requested_ids: Sequence[str],
    local_paths: Sequence[Path],
) -> List[Dict[str, Any]]:
    selected = []
    if use_all:
        ids = archive.case_ids()
    else:
        ids = list(requested_ids)
    for case_id in ids:
        selected.append(archive.read_case(case_id))
    for path in local_paths:
        selected.append(read_local_case(Path(path)))
    return selected


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run selected Switchyard strategies on v2 cases, export executed explicit edge_ids, "
            "and independently replay them with the operator-supplied external evaluator."
        )
    )
    parser.add_argument("--zip", dest="zip_path", type=Path, default=DEFAULT_ZIP,
                        help=f"operator-supplied benchmarks_v2.zip (default: {DEFAULT_ZIP})")
    parser.add_argument("--expect-sha256", help="pin the expected sha256 of the whole zip")
    parser.add_argument("--cases", nargs="+", default=[],
                        help="case IDs from the archive manifest; comma-separated values are accepted")
    parser.add_argument("--all", action="store_true", help="select all cases in the archive manifest (full 1000)")
    parser.add_argument("--case-json", action="append", type=Path, default=[],
                        help="additional local case JSON path; may be repeated")
    parser.add_argument("--strategies", nargs="+", choices=STRATEGIES, default=list(STRATEGIES),
                        help="strategies to run (default: greedy hill anneal)")
    parser.add_argument("--seeds", nargs="+", type=int, default=[0],
                        help="runner seeds (default: 0)")
    parser.add_argument("--budget", type=float, default=60.0,
                        help="runner move/time budget passed through unchanged (default: 60)")
    parser.add_argument("--out", type=Path, default=Path("artifacts/common-benchmark"),
                        help="output directory (default: artifacts/common-benchmark)")
    parser.add_argument("--allow-incomplete", action="store_true",
                        help="return zero even when rows are errors, mismatches, or incomplete")
    parser.add_argument("--probe", action="store_true",
                        help="verify archive and benchmark-role availability without running cases")
    return parser


def validate_cli_selection(parser: argparse.ArgumentParser, args: argparse.Namespace) -> List[str]:
    requested = expand_case_ids(args.cases)
    if args.all and (requested or args.case_json):
        parser.error("--all cannot be combined with --cases or --case-json")
    if not args.probe and not args.all and not requested and not args.case_json:
        parser.error("select cases with --cases/--case-json or use --all; alternatively use --probe")
    duplicates = len(requested) != len(set(requested))
    if duplicates:
        parser.error("--cases contains duplicate case IDs")
    return requested


def print_artifact_locations(output_dir: Path) -> None:
    print(f"summary_csv={output_dir / SUMMARY_CSV_NAME}")
    print(f"summary_json={output_dir / SUMMARY_JSON_NAME}")
    print(f"operator_message={output_dir / OPERATOR_MESSAGE_NAME}")
    print(f"routes_directory={output_dir / ROUTES_DIRECTORY}")
    print(f"external_directory={output_dir / EXTERNAL_DIRECTORY}")


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    requested = validate_cli_selection(parser, args)
    try:
        with ExternalArchive(args.zip_path, expected_sha256=args.expect_sha256) as archive:
            evaluator = archive.evaluator()
            runner, detail = load_internal_runner()
            role = runner_role(runner, detail)
            provenance = archive.provenance()

            if args.probe:
                summary = make_summary([], [], list(args.strategies), list(args.seeds), args.budget, provenance, role)
                write_summary_artifacts(args.out, summary)
                print(role["message"])
                print_artifact_locations(args.out)
                return 0

            try:
                cases = select_cases(archive, args.all, requested, args.case_json)
            except Exception as exc:
                print(f"case selection error: {type(exc).__name__}: {exc}", file=sys.stderr)
                return 2

            if runner is None:
                summary = make_summary([], cases, list(args.strategies), list(args.seeds), args.budget, provenance, role)
                write_summary_artifacts(args.out, summary)
                print(role["message"], file=sys.stderr)
                print_artifact_locations(args.out)
                return 2

            summary = execute_benchmark(
                cases,
                list(args.strategies),
                list(args.seeds),
                args.budget,
                args.out,
                runner,
                evaluator,
                provenance,
                role=role,
            )
    except Exception as exc:
        print(f"benchmark setup error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    print(role["message"])
    print_artifact_locations(args.out)
    failing = [row for row in summary["rows"] if row["status"] != "ok"]
    print(f"rows_total={len(summary['rows'])} rows_not_ok={len(failing)}")
    if failing and not args.allow_incomplete:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
