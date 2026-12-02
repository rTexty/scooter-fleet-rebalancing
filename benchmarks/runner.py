"""Run integrated Switchyard simulations and export evidence artifacts.

The runner deliberately does not implement routing, optimization, simulation or
validation itself.  It loads the peer-owned integrated modules through the
frozen contract, executes a real simulation, independently validates the trace,
and serializes only observed results.  If either integration boundary is absent
the run fails explicitly instead of producing synthetic benchmark outcomes.

Usage examples::

    python3 -m benchmarks.runner --help
    python3 -m benchmarks.runner --suite base --algorithm greedy --seed 0 --out artifacts/base
    python3 -m benchmarks.runner --scenario medium_canal_bend_daytime --algorithm hill
    python3 -m benchmarks.runner --zip artifacts/switchyard_benchmarks.zip --package-only
"""

from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import html
import importlib
import json
import math
import sys
import time
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[1]
SCENARIO_DIR = Path(__file__).resolve().parent / "scenarios"
ALGORITHMS = ("greedy", "hill", "anneal")
BASE_CASES = (
    "easy_mill_district_morning",
    "medium_canal_bend_daytime",
    "hard_volga_heights_evening",
)
STRESS_PREFIX = "stress_"
SUMMARY_FIELDS = [
    "scenario_id",
    "title",
    "difficulty",
    "period",
    "algorithm",
    "seed",
    "valid",
    "complete",
    "deadline_ok",
    "remaining",
    "distance_km",
    "makespan_minutes",
    "runtime_ms",
    "replan_ms",
    "convergence_iterations",
    "trace_records",
    "route_stops",
]
ALLOCATION_FIELDS = [
    "station_id",
    "name",
    "kind",
    "node_id",
    "initial",
    "target",
    "final",
    "picked_up",
    "dropped_off",
    "net_change",
    "target_gap",
    "balanced",
]
TIME_FIELDS = [
    "row_type",
    "minute",
    "truck_id",
    "edge_id",
    "station_id",
    "pickup",
    "drop",
    "depart_minute",
    "arrive_minute",
    "elapsed_minutes",
    "distance_km",
    "road_kind",
    "edge_ids",
    "factor",
]


class IntegrationUnavailableError(RuntimeError):
    """Raised when peer-owned simulation or validation cannot be imported."""


def read_json(path: Path) -> Any:
    with path.open(encoding="utf-8-sig") as stream:
        return json.load(stream)


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def scenario_index(scenario_dir: Path | str = SCENARIO_DIR) -> dict[str, Path]:
    directory = Path(scenario_dir)
    result = {}
    if not directory.exists():
        return result
    for path in sorted(directory.glob("*.json")):
        try:
            payload = read_json(path)
        except (OSError, json.JSONDecodeError):
            continue
        case_id = payload.get("id") if isinstance(payload, dict) else None
        if isinstance(case_id, str) and case_id:
            result[case_id] = path
    return result


def load_scenario(reference: str | Path, scenario_dir: Path | str = SCENARIO_DIR) -> tuple[str, dict, Path]:
    """Load a case by scenario ID or explicit JSON path."""
    candidate = Path(reference)
    path: Path | None = None
    if candidate.exists():
        path = candidate
    elif str(reference).endswith(".json") and (Path(scenario_dir) / str(reference)).exists():
        path = Path(scenario_dir) / str(reference)
    else:
        index = scenario_index(scenario_dir)
        key = str(reference)
        if key in index:
            path = index[key]
        elif key.endswith(".json") and key[:-5] in index:
            path = index[key[:-5]]
    if path is None:
        known = ", ".join(sorted(scenario_index(scenario_dir))) or "none"
        raise FileNotFoundError(f"unknown scenario {reference!r}; available scenario IDs: {known}")
    case = read_json(path)
    if not isinstance(case, dict) or not isinstance(case.get("id"), str):
        raise ValueError(f"{path} does not contain a benchmark case with a string id")
    return case["id"], case, path


def load_integration():
    """Import the frozen peer boundaries without implementing their scope here."""
    try:
        simulation_module = importlib.import_module("backend.simulation")
        validator_module = importlib.import_module("benchmarks.validator")
        simulation = simulation_module.Simulation
        validate = validator_module.validate
    except (ImportError, AttributeError) as error:
        raise IntegrationUnavailableError(
            "integrated backend.simulation.Simulation and benchmarks.validator.validate are required; "
            "merge the peer workstreams or run in the integrated worktree"
        ) from error
    return simulation, validate


def executed_v2_routes(case: Mapping[str, Any], trace: Sequence[Mapping[str, Any]]) -> list[dict]:
    """Convert observed trace records into the external v2 route-sheet shape.

    Every service record becomes a stop.  ``edge_ids`` are exactly the edges
    entered by that truck since its previous service record, as required by the
    frozen contract.  No planned or unexecuted movement is added.
    """
    truck_order = [str(truck.get("id")) for truck in case.get("trucks", []) if truck.get("id") is not None]
    routes = {truck_id: {"truck_id": truck_id, "stops": []} for truck_id in truck_order}
    entered_since_service = {truck_id: [] for truck_id in truck_order}

    for record in trace:
        if not isinstance(record, Mapping):
            continue
        record_type = record.get("type")
        truck_id = record.get("truck_id")
        if not isinstance(truck_id, str) or truck_id not in routes:
            continue
        if record_type == "enter":
            edge = record.get("edge_id")
            if isinstance(edge, str):
                entered_since_service[truck_id].append(edge)
        elif record_type == "service":
            station_id = record.get("station_id")
            pickup = record.get("pickup")
            drop = record.get("drop")
            if not isinstance(station_id, str) or type(pickup) is not int or type(drop) is not int:
                continue
            routes[truck_id]["stops"].append(
                {
                    "station_id": station_id,
                    "pickup": pickup,
                    "drop": drop,
                    "edge_ids": list(entered_since_service[truck_id]),
                }
            )
            entered_since_service[truck_id] = []
    return [routes[truck_id] for truck_id in truck_order]


def run_case(case: Mapping[str, Any], algorithm: str = "hill", seed: int = 0, budget: float = 60) -> dict:
    """Execute and independently validate one benchmark case.

    The returned dictionary intentionally matches the frozen contract exactly:
    scenario identity, algorithm parameters, validator metrics, wall-clock cost,
    replanning cost, solver convergence history, executed v2 routes and trace.
    """
    if algorithm not in ALGORITHMS:
        raise ValueError(f"algorithm must be one of {', '.join(ALGORITHMS)}")
    if not isinstance(case, Mapping) or not isinstance(case.get("id"), str):
        raise ValueError("case must be a benchmark dictionary with a string id")
    simulation_class, validate = load_integration()

    started = time.perf_counter()
    local_case = copy.deepcopy(dict(case))
    simulation = simulation_class(local_case, algorithm=algorithm, seed=seed, budget=budget)
    final = simulation.run()
    if not isinstance(final, Mapping) or not isinstance(final.get("trace"), list):
        raise TypeError("integrated simulation did not return a final snapshot containing a trace list")
    trace = copy.deepcopy(final["trace"])
    metrics = validate(copy.deepcopy(local_case), copy.deepcopy(trace))
    if not isinstance(metrics, Mapping):
        raise TypeError("integrated validator did not return a metrics dictionary")
    runtime_ms = (time.perf_counter() - started) * 1000.0

    replan_ms = 0.0
    incidents = final.get("incidents", [])
    if isinstance(incidents, list):
        for incident in incidents:
            if isinstance(incident, Mapping) and isinstance(incident.get("latency_ms"), (int, float)):
                replan_ms += float(incident["latency_ms"])

    inspector = final.get("inspector", {})
    history = inspector.get("history", []) if isinstance(inspector, Mapping) else []
    return {
        "scenario_id": case["id"],
        "algorithm": algorithm,
        "seed": int(seed),
        "metrics": copy.deepcopy(dict(metrics)),
        "runtime_ms": round(runtime_ms, 6),
        "replan_ms": round(replan_ms, 6),
        "convergence": copy.deepcopy(history if isinstance(history, list) else []),
        "routes": executed_v2_routes(local_case, trace),
        "trace": trace,
    }


def _number(value: Any) -> float | None:
    if isinstance(value, (int, float)) and math.isfinite(value):
        return float(value)
    return None


def allocation_rows(case: Mapping[str, Any], trace: Sequence[Mapping[str, Any]], metrics: Mapping[str, Any]) -> list[dict]:
    picked_up: dict[str, int] = defaultdict(int)
    dropped_off: dict[str, int] = defaultdict(int)
    for record in trace:
        if not isinstance(record, Mapping) or record.get("type") != "service":
            continue
        station_id = record.get("station_id")
        if not isinstance(station_id, str):
            continue
        if type(record.get("pickup")) is int:
            picked_up[station_id] += int(record["pickup"])
        if type(record.get("drop")) is int:
            dropped_off[station_id] += int(record["drop"])

    final_inventory = metrics.get("inventory", {}) if isinstance(metrics, Mapping) else {}
    rows = []
    for station in case.get("stations", []):
        station_id = station.get("id")
        initial = station.get("available")
        target = station.get("target")
        final = final_inventory.get(station_id) if isinstance(final_inventory, Mapping) else None
        rows.append(
            {
                "station_id": station_id,
                "name": station.get("name", station_id),
                "kind": station.get("kind", ""),
                "node_id": station.get("node_id"),
                "initial": initial,
                "target": target,
                "final": final,
                "picked_up": picked_up.get(station_id, 0),
                "dropped_off": dropped_off.get(station_id, 0),
                "net_change": final - initial if isinstance(final, int) and isinstance(initial, int) else "",
                "target_gap": target - final if isinstance(target, int) and isinstance(final, int) else "",
                "balanced": final == target if isinstance(final, int) else False,
            }
        )
    return rows


def operation_time_rows(case: Mapping[str, Any], trace: Sequence[Mapping[str, Any]]) -> list[dict]:
    edges = {edge.get("id"): edge for edge in case.get("edges", []) if isinstance(edge, Mapping)}
    in_flight: dict[str, dict] = {}
    rows: list[dict] = []
    for record in trace:
        if not isinstance(record, Mapping):
            continue
        record_type = record.get("type")
        minute = record.get("minute")
        row = {field: "" for field in TIME_FIELDS}
        if record_type == "enter":
            truck_id = record.get("truck_id")
            edge_id = record.get("edge_id")
            if isinstance(truck_id, str) and isinstance(edge_id, str) and isinstance(minute, (int, float)):
                in_flight[truck_id] = {"edge_id": edge_id, "minute": float(minute)}
            continue
        if record_type == "exit":
            truck_id = record.get("truck_id")
            edge_id = record.get("edge_id")
            if not isinstance(truck_id, str) or not isinstance(edge_id, str) or not isinstance(minute, (int, float)):
                continue
            entry = in_flight.pop(truck_id, None)
            if not entry or entry["edge_id"] != edge_id:
                continue
            edge = edges.get(edge_id, {})
            row.update(
                {
                    "row_type": "traversal",
                    "minute": round(float(minute), 9),
                    "truck_id": truck_id,
                    "edge_id": edge_id,
                    "depart_minute": round(entry["minute"], 9),
                    "arrive_minute": round(float(minute), 9),
                    "elapsed_minutes": round(float(minute) - entry["minute"], 9),
                    "distance_km": edge.get("distance_km", ""),
                }
            )
        elif record_type == "service":
            row.update(
                {
                    "row_type": "service",
                    "minute": minute,
                    "truck_id": record.get("truck_id", ""),
                    "station_id": record.get("station_id", ""),
                    "pickup": record.get("pickup", ""),
                    "drop": record.get("drop", ""),
                }
            )
        elif record_type == "road":
            row.update(
                {
                    "row_type": "road",
                    "minute": minute,
                    "road_kind": record.get("kind", ""),
                    "edge_ids": ";".join(str(value) for value in record.get("edge_ids", [])),
                    "factor": record.get("factor", ""),
                }
            )
        else:
            continue
        rows.append(row)
    return rows


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fieldnames: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(fieldnames), extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fieldnames})


def convergence_svg(history: Sequence[Mapping[str, Any]], title: str) -> str:
    """Render observed solver history as a dependency-free SVG chart."""
    width, height = 760, 300
    left, right, top, bottom = 56, 24, 42, 48
    plot_w = width - left - right
    plot_h = height - top - bottom
    safe_title = html.escape(title)
    rows = []
    for position, item in enumerate(history):
        iteration = _number(item.get("iteration")) if isinstance(item, Mapping) else None
        distance = _number(item.get("distance_km")) if isinstance(item, Mapping) else None
        makespan = _number(item.get("makespan_minutes")) if isinstance(item, Mapping) else None
        if iteration is None or distance is None or makespan is None:
            continue
        rows.append((iteration, distance, makespan, bool(item.get("accepted"))))

    if not rows:
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
            f'<rect width="100%" height="100%" fill="#fbfaf6"/><text x="{width / 2}" y="80" text-anchor="middle" '
            f'font-family="system-ui" font-size="20">{safe_title}</text><text x="{width / 2}" y="150" text-anchor="middle" '
            f'font-family="system-ui" font-size="14" fill="#59635f">No convergence history was returned by the integrated solver.</text></svg>\n'
        )

    min_iteration = min(row[0] for row in rows)
    max_iteration = max(row[0] for row in rows)
    max_distance = max(row[1] for row in rows) or 1.0
    max_makespan = max(row[2] for row in rows) or 1.0
    span_iteration = max(max_iteration - min_iteration, 1.0)

    def point(row: tuple[float, float, float, bool], value_index: int) -> tuple[float, float]:
        x = left + ((row[0] - min_iteration) / span_iteration) * plot_w
        maximum = max_distance if value_index == 1 else max_makespan
        y = top + plot_h - (row[value_index] / maximum) * plot_h
        return x, y

    distance_points = " ".join(f"{x:.2f},{y:.2f}" for x, y in (point(row, 1) for row in rows))
    makespan_points = " ".join(f"{x:.2f},{y:.2f}" for x, y in (point(row, 2) for row in rows))
    grid = []
    for step in range(5):
        y = top + plot_h * step / 4
        grid.append(f'<line x1="{left}" x2="{width - right}" y1="{y:.2f}" y2="{y:.2f}" stroke="#d8ddd6" stroke-width="1"/>')
    markers = []
    for row in rows:
        x, y = point(row, 1)
        color = "#177d69" if row[3] else "#bd573a"
        markers.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="4" fill="{color}"><title>iteration {row[0]:g}, distance {row[1]:g} km</title></circle>')
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="Solver convergence chart">
<rect width="100%" height="100%" fill="#fbfaf6"/>
<text x="{left}" y="24" font-family="system-ui" font-size="19" font-weight="650" fill="#183c38">{safe_title}</text>
{''.join(grid)}
<line x1="{left}" x2="{left}" y1="{top}" y2="{top + plot_h}" stroke="#59635f"/>
<line x1="{left}" x2="{width - right}" y1="{top + plot_h}" y2="{top + plot_h}" stroke="#59635f"/>
<polyline points="{distance_points}" fill="none" stroke="#177d69" stroke-width="2.5"/>
<polyline points="{makespan_points}" fill="none" stroke="#315f9f" stroke-width="2" stroke-dasharray="6 4"/>
{''.join(markers)}
<text x="{left}" y="{height - 14}" font-family="system-ui" font-size="12" fill="#59635f">iteration {min_iteration:g}–{max_iteration:g}; accepted points green, rejected red</text>
<text x="{width - right}" y="24" text-anchor="end" font-family="system-ui" font-size="12" fill="#177d69">distance km, max {max_distance:g}</text>
<text x="{width - right}" y="40" text-anchor="end" font-family="system-ui" font-size="12" fill="#315f9f">makespan minutes, max {max_makespan:g}</text>
</svg>
'''


def safe_slug(value: str) -> str:
    return "".join(character if character.isalnum() or character in "._-" else "_" for character in value)


def result_slug(result: Mapping[str, Any]) -> str:
    return safe_slug(f"{result['scenario_id']}.{result['algorithm']}.seed{result['seed']}")


def summary_row(result: Mapping[str, Any], case: Mapping[str, Any] | None) -> dict:
    metrics = result.get("metrics", {})
    return {
        "scenario_id": result.get("scenario_id"),
        "title": case.get("title", "") if isinstance(case, Mapping) else "",
        "difficulty": case.get("difficulty", "") if isinstance(case, Mapping) else "",
        "period": case.get("period", "") if isinstance(case, Mapping) else "",
        "algorithm": result.get("algorithm"),
        "seed": result.get("seed"),
        "valid": metrics.get("valid") if isinstance(metrics, Mapping) else "",
        "complete": metrics.get("complete") if isinstance(metrics, Mapping) else "",
        "deadline_ok": metrics.get("deadline_ok") if isinstance(metrics, Mapping) else "",
        "remaining": metrics.get("remaining") if isinstance(metrics, Mapping) else "",
        "distance_km": metrics.get("distance_km") if isinstance(metrics, Mapping) else "",
        "makespan_minutes": metrics.get("makespan_minutes") if isinstance(metrics, Mapping) else "",
        "runtime_ms": result.get("runtime_ms"),
        "replan_ms": result.get("replan_ms"),
        "convergence_iterations": len(result.get("convergence", [])),
        "trace_records": len(result.get("trace", [])),
        "route_stops": sum(len(route.get("stops", [])) for route in result.get("routes", [])),
    }


def export_results(
    results: Sequence[Mapping[str, Any]],
    out_dir: Path | str,
    *,
    cases: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict:
    """Write run JSON, v2 route sheets, traces, allocations, timings and summaries."""
    destination = Path(out_dir)
    destination.mkdir(parents=True, exist_ok=True)
    files: list[str] = []
    summaries = []
    case_map = cases or {}

    def remember(path: Path) -> None:
        files.append(str(path.relative_to(destination)))

    for result in results:
        slug = result_slug(result)
        scenario_id = str(result.get("scenario_id"))
        case = case_map.get(scenario_id)
        trace = result.get("trace", [])
        routes = result.get("routes", [])

        run_path = destination / "runs" / f"{slug}.json"
        write_json(run_path, result)
        remember(run_path)

        route_path = destination / "routes" / f"{slug}.routes.json"
        write_json(route_path, {"routes": routes})
        remember(route_path)

        trace_path = destination / "traces" / f"{slug}.trace.json"
        write_json(trace_path, trace)
        remember(trace_path)

        if isinstance(case, Mapping):
            allocations = allocation_rows(case, trace, result.get("metrics", {}))
            times = operation_time_rows(case, trace)
        else:
            allocations = []
            times = []
        allocation_csv = destination / "allocations" / f"{slug}.allocations.csv"
        allocation_json = destination / "allocations" / f"{slug}.allocations.json"
        write_csv(allocation_csv, allocations, ALLOCATION_FIELDS)
        write_json(allocation_json, {"scenario_id": scenario_id, "allocations": allocations})
        remember(allocation_csv)
        remember(allocation_json)

        times_csv = destination / "times" / f"{slug}.times.csv"
        times_json = destination / "times" / f"{slug}.times.json"
        write_csv(times_csv, times, TIME_FIELDS)
        write_json(times_json, {"scenario_id": scenario_id, "times": times})
        remember(times_csv)
        remember(times_json)

        chart_path = destination / "convergence" / f"{slug}.svg"
        chart_path.parent.mkdir(parents=True, exist_ok=True)
        chart_path.write_text(convergence_svg(result.get("convergence", []), f"{scenario_id} · {result.get('algorithm')} · seed {result.get('seed')}"), encoding="utf-8")
        remember(chart_path)
        summaries.append(summary_row(result, case))

    summary_csv = destination / "summary.csv"
    summary_json = destination / "summary.json"
    write_csv(summary_csv, summaries, SUMMARY_FIELDS)
    write_json(summary_json, {"runs": summaries})
    remember(summary_csv)
    remember(summary_json)

    manifest = {"run_count": len(results), "files": sorted(files)}
    manifest_path = destination / "manifest.json"
    write_json(manifest_path, manifest)
    files.append("manifest.json")
    manifest["files"] = sorted(files)
    write_json(manifest_path, manifest)
    return manifest


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _zip_write_bytes(archive: zipfile.ZipFile, arcname: str, data: bytes) -> None:
    info = zipfile.ZipInfo(arcname, date_time=(2024, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    archive.writestr(info, data)


def build_standalone_zip(
    destination: Path | str,
    *,
    scenario_dir: Path | str = SCENARIO_DIR,
    validator_path: Path | str | None = None,
    schema_dir: Path | str | None = None,
    readme_path: Path | str | None = None,
) -> dict:
    """Package scenarios, schemas and the independent validator as one zip.

    The validator and schemas are peer-owned integration inputs.  They must be
    present in the integrated worktree; this function fails rather than shipping
    a misleading partial package.
    """
    destination = Path(destination)
    scenarios = sorted(Path(scenario_dir).glob("*.json")) if Path(scenario_dir).exists() else []
    if not scenarios:
        raise FileNotFoundError(f"no scenario JSON files found in {scenario_dir}")
    validator = Path(validator_path) if validator_path is not None else ROOT / "benchmarks" / "validator.py"
    schemas = Path(schema_dir) if schema_dir is not None else ROOT / "benchmarks" / "schemas"
    if not validator.exists():
        raise FileNotFoundError(f"peer validator is required for a standalone package: {validator}")
    schema_files = sorted(schemas.glob("*.json")) if schemas.exists() else []
    if not schema_files:
        raise FileNotFoundError(f"peer JSON schemas are required for a standalone package: {schemas}")
    readme = Path(readme_path) if readme_path is not None else ROOT / "benchmarks" / "README.md"

    prefix = "switchyard_benchmarks"
    entries: list[tuple[str, bytes]] = []
    scenario_ids = []
    for path in scenarios:
        data = path.read_bytes()
        entries.append((f"{prefix}/scenarios/{path.name}", data))
        try:
            scenario_ids.append(json.loads(data.decode("utf-8-sig")).get("id", path.stem))
        except (UnicodeDecodeError, json.JSONDecodeError):
            scenario_ids.append(path.stem)
    entries.append((f"{prefix}/validator.py", validator.read_bytes()))
    for path in schema_files:
        entries.append((f"{prefix}/schemas/{path.name}", path.read_bytes()))
    entries.append((f"{prefix}/generate.py", (ROOT / "benchmarks" / "generate.py").read_bytes()))
    if readme.exists():
        entries.append((f"{prefix}/README.md", readme.read_bytes()))

    file_manifest = [
        {"path": arcname, "sha256": _sha256(data), "bytes": len(data)}
        for arcname, data in sorted(entries)
    ]
    manifest = {
        "package": prefix,
        "format": "benchmarks_v2",
        "scenario_count": len(scenarios),
        "scenario_ids": sorted(str(value) for value in scenario_ids),
        "schema_count": len(schema_files),
        "generated_by": "benchmarks.runner.build_standalone_zip",
        "deterministic_zip": True,
        "files": file_manifest,
    }
    entries.append((f"{prefix}/manifest.json", (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")))

    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, "w") as archive:
        for arcname, data in sorted(entries):
            _zip_write_bytes(archive, arcname, data)
    return manifest


def _split_values(values: Iterable[str]) -> list[str]:
    result = []
    for value in values:
        result.extend(part.strip() for part in str(value).split(",") if part.strip())
    return result


def select_scenarios(args: argparse.Namespace) -> list[str]:
    explicit = _split_values(args.scenario or [])
    if explicit:
        selected = explicit
    elif args.suite == "demo":
        selected = ["medium_canal_bend_daytime"]
    elif args.suite == "base":
        selected = list(BASE_CASES)
    elif args.suite == "stress":
        selected = sorted(case_id for case_id in scenario_index(args.scenario_dir) if case_id.startswith(STRESS_PREFIX))
    elif args.suite == "control":
        selected = ["junction"]
    else:
        selected = sorted(scenario_index(args.scenario_dir))
    deduplicated = []
    for value in selected:
        if value not in deduplicated:
            deduplicated.append(value)
    return deduplicated


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Execute real integrated Switchyard benchmark simulations and export evidence artifacts.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--scenario", action="append", help="scenario ID, file name or path; repeat or comma-separate")
    parser.add_argument("--suite", choices=("demo", "base", "stress", "control", "all"), default="demo", help="predefined scenario suite used when --scenario is absent")
    parser.add_argument("--algorithm", action="append", help="algorithm: greedy, hill or anneal; repeat or comma-separate")
    parser.add_argument("--seed", action="append", help="integer solver seed; repeat or comma-separate")
    parser.add_argument("--budget", type=float, default=60.0, help="solver budget passed to the integrated simulation")
    parser.add_argument("--scenario-dir", type=Path, default=SCENARIO_DIR, help="directory containing benchmarks_v2 scenario JSON files")
    parser.add_argument("--out", type=Path, default=ROOT / "benchmarks" / "results", help="artifact output directory")
    parser.add_argument("--zip", dest="zip_path", type=Path, help="write a standalone scenario/schema/validator zip to this path")
    parser.add_argument("--package-only", action="store_true", help="write --zip and exit without executing simulations")
    parser.add_argument("--list", action="store_true", help="list available scenario IDs and exit")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.list:
        for case_id in sorted(scenario_index(args.scenario_dir)):
            print(case_id)
        return 0

    if args.zip_path:
        try:
            manifest = build_standalone_zip(args.zip_path, scenario_dir=args.scenario_dir)
        except (OSError, ValueError) as error:
            print(f"error: standalone package was not written: {error}", file=sys.stderr)
            return 2
        print(f"wrote standalone package {args.zip_path} with {manifest['scenario_count']} scenarios")
        if args.package_only:
            return 0
    elif args.package_only:
        print("error: --package-only requires --zip", file=sys.stderr)
        return 2

    algorithms = _split_values(args.algorithm or []) or ["hill"]
    unknown_algorithms = [value for value in algorithms if value not in ALGORITHMS]
    if unknown_algorithms:
        print(f"error: unknown algorithm(s): {', '.join(unknown_algorithms)}", file=sys.stderr)
        return 2
    seed_values = []
    try:
        for value in args.seed or []:
            if isinstance(value, int):
                seed_values.append(value)
            else:
                seed_values.extend(int(part) for part in str(value).split(",") if part.strip())
    except ValueError:
        print("error: --seed values must be integers", file=sys.stderr)
        return 2
    seeds = seed_values or [0]

    cases: dict[str, Mapping[str, Any]] = {}
    ordered_cases = []
    try:
        for reference in select_scenarios(args):
            case_id, case, _ = load_scenario(reference, args.scenario_dir)
            cases[case_id] = case
            ordered_cases.append(case)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"error: could not load scenario: {error}", file=sys.stderr)
        return 2

    results = []
    try:
        for case in ordered_cases:
            for algorithm in algorithms:
                for seed in seeds:
                    results.append(run_case(case, algorithm=algorithm, seed=seed, budget=args.budget))
    except IntegrationUnavailableError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    except (TypeError, ValueError) as error:
        print(f"error: integrated run failed without producing results: {error}", file=sys.stderr)
        return 2

    manifest = export_results(results, args.out, cases=cases)
    valid = sum(1 for result in results if result["metrics"].get("valid"))
    complete = sum(1 for result in results if result["metrics"].get("complete"))
    print(f"wrote {len(manifest['files'])} files for {len(results)} run(s) to {args.out}")
    print(f"validator outcomes: {valid}/{len(results)} legal traces, {complete}/{len(results)} complete redistributions")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
