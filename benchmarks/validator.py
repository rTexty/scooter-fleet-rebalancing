"""Independent replay validator for benchmarks_v2 execution traces.

The validator is deliberately standalone: it uses only the input case and the
trace, never a solver plan, reported metrics, or backend implementation.

Standalone usage::

    python3 -m benchmarks.validator CASE.json TRACE.json

``TRACE.json`` may be either a raw trace list or a JSON object containing a
``trace`` field, such as a full benchmark output. The validation result is
written to stdout as JSON. The process exits with status 0 when the trace is
legal and 1 when it is not; completeness and deadline compliance are reported
as separate fields and do not change the exit status.

Replay conventions: a close record reconciles a scheduled input closure when
its edge and minute match, unless it carries ``source: "manual"``. Close and
open records are idempotent so a manual pre-close does not make the later
scheduled closure impossible to record. Unscheduled road records are treated
as operator events. Entering an edge commits its full distance and its period
travel time multiplied by the traffic factor in force at entry; later closures
or traffic changes do not reprice that in-flight traversal.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

PERIODS = ("morning", "daytime", "evening", "night")
TIME_EPS = 1e-7
CAPACITY = 10


def _is_number(value: Any) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def _is_nonnegative_int(value: Any) -> bool:
    return type(value) is int and value >= 0


def _time_equal(left: float, right: float) -> bool:
    return math.isclose(left, right, rel_tol=1e-9, abs_tol=TIME_EPS)


def _minute_text(value: float) -> str:
    return f"{value:.9f}".rstrip("0").rstrip(".")


def _index_by_id(items: Any, label: str, errors: list[str]) -> dict[str, dict[str, Any]]:
    if not isinstance(items, list):
        errors.append(f"case: {label}s must be a list")
        return {}
    result: dict[str, dict[str, Any]] = {}
    for position, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append(f"case: {label} at index {position} must be an object")
            continue
        identifier = item.get("id")
        if not isinstance(identifier, str) or not identifier:
            errors.append(f"case: {label} at index {position} has a missing or invalid id")
            continue
        if identifier in result:
            errors.append(f"case: duplicate {label} id '{identifier}'")
            continue
        result[identifier] = item
    return result


def _valid_minute(value: Any) -> bool:
    return _is_number(value) and value >= 0


def _read_case(case: Any, errors: list[str]) -> dict[str, Any]:
    """Validate the parts of a v2 case needed for safe independent replay."""
    if not isinstance(case, dict):
        errors.append("case: input must be a JSON object")
        return {
            "period": "daytime",
            "deadline": 0.0,
            "nodes": {},
            "edges": {},
            "stations": {},
            "trucks": {},
            "scheduled": [],
            "edge_ok": set(),
        }

    if case.get("version") != 2:
        errors.append("case: version must be 2")
    period = case.get("period")
    if period not in PERIODS:
        errors.append("case: period must be one of morning, daytime, evening, night")
        period = "daytime"
    deadline = case.get("deadline_minutes")
    if not _is_number(deadline) or deadline < 0:
        errors.append("case: deadline_minutes must be a nonnegative finite number")
        deadline = 0.0

    nodes = _index_by_id(case.get("nodes"), "node", errors)
    for node in nodes.values():
        for coordinate in ("x_km", "y_km"):
            if coordinate in node and not _is_number(node[coordinate]):
                errors.append(f"case: node '{node['id']}' has non-finite {coordinate}")

    edges = _index_by_id(case.get("edges"), "edge", errors)
    edge_ok: set[str] = set()
    for edge_id, edge in edges.items():
        usable = True
        source = edge.get("from")
        target = edge.get("to")
        if (
            not isinstance(source, str)
            or not isinstance(target, str)
            or source not in nodes
            or target not in nodes
            or source == target
        ):
            errors.append(f"case: edge '{edge_id}' has invalid endpoints")
            usable = False
        distance = edge.get("distance_km")
        if not _is_number(distance) or distance < 0:
            errors.append(f"case: edge '{edge_id}' distance_km must be nonnegative and finite")
            usable = False
        minutes = edge.get("travel_minutes")
        if not isinstance(minutes, dict) or any(period_name not in minutes for period_name in PERIODS):
            errors.append(f"case: edge '{edge_id}' must provide travel_minutes for all four periods")
            usable = False
        else:
            for period_name in PERIODS:
                value = minutes[period_name]
                if not _is_number(value) or value < 0:
                    errors.append(
                        f"case: edge '{edge_id}' travel_minutes.{period_name} must be nonnegative and finite"
                    )
                    usable = False
        if usable:
            edge_ok.add(edge_id)

    stations = _index_by_id(case.get("stations"), "station", errors)
    for station_id, station in stations.items():
        station_node = station.get("node_id")
        if not isinstance(station_node, str) or station_node not in nodes:
            errors.append(f"case: station '{station_id}' references an unknown node")
        for field in ("available", "target"):
            if not _is_nonnegative_int(station.get(field)):
                errors.append(f"case: station '{station_id}' {field} must be a nonnegative integer")

    trucks = _index_by_id(case.get("trucks"), "truck", errors)
    for truck_id, truck in trucks.items():
        start_node = truck.get("start_node_id")
        if not isinstance(start_node, str) or start_node not in nodes:
            errors.append(f"case: truck '{truck_id}' references an unknown start node")
        capacity = truck.get("capacity")
        if type(capacity) is not int or capacity != CAPACITY:
            errors.append(f"case: truck '{truck_id}' capacity must be integer {CAPACITY}")
        initial_load = truck.get("initial_load")
        if type(initial_load) is not int or initial_load != 0:
            errors.append(f"case: truck '{truck_id}' initial_load must be integer 0")

    if all(_is_nonnegative_int(s.get(field)) for s in stations.values()
           for field in ("available", "target")):
        if sum(s["available"] - s["target"] for s in stations.values()) != 0:
            errors.append("case: total available scooters must equal total target scooters")

    raw_events = case.get("events")
    scheduled: list[dict[str, Any]] = []
    if not isinstance(raw_events, list):
        errors.append("case: events must be a list")
    else:
        seen_scheduled_edges: set[tuple[str, float]] = set()
        for position, event in enumerate(raw_events):
            if not isinstance(event, dict):
                errors.append(f"case: event at index {position} must be an object")
                continue
            minute = event.get("at_minute")
            edge_ids = event.get("edge_ids")
            event_usable = True
            if not _valid_minute(minute):
                errors.append(f"case: event at index {position} has an invalid at_minute")
                event_usable = False
            if (
                not isinstance(edge_ids, list)
                or not edge_ids
                or any(not isinstance(edge_id, str) or not edge_id for edge_id in edge_ids)
            ):
                errors.append(f"case: event at index {position} must list at least one edge id string")
                event_usable = False
                edge_ids = []
            elif len(set(edge_ids)) != len(edge_ids):
                errors.append(f"case: event at index {position} repeats an edge id")
                event_usable = False
            for edge_id in edge_ids:
                if edge_id not in edges:
                    errors.append(f"case: event at index {position} references unknown edge '{edge_id}'")
                    event_usable = False
            if event_usable:
                for edge_id in edge_ids:
                    occurrence = (edge_id, float(minute))
                    if occurrence in seen_scheduled_edges:
                        errors.append(
                            f"case: edge '{edge_id}' has duplicate scheduled closures at minute "
                            f"{_minute_text(float(minute))}"
                        )
                        event_usable = False
                    else:
                        seen_scheduled_edges.add(occurrence)
            if event_usable:
                scheduled.append({"minute": float(minute), "edge_ids": list(edge_ids)})

    return {
        "period": period,
        "deadline": float(deadline),
        "nodes": nodes,
        "edges": edges,
        "stations": stations,
        "trucks": trucks,
        "scheduled": scheduled,
        "edge_ok": edge_ok,
    }


def _trace_minute(record: dict[str, Any], index: int, errors: list[str]) -> float | None:
    minute = record.get("minute")
    if not _valid_minute(minute):
        errors.append(f"trace[{index}]: minute must be a nonnegative finite number")
        return None
    return float(minute)


def _string_field(record: dict[str, Any], field: str, index: int, errors: list[str]) -> str | None:
    value = record.get(field)
    if not isinstance(value, str) or not value:
        errors.append(f"trace[{index}]: {field} must be a nonempty string")
        return None
    return value


def _quantity(record: dict[str, Any], field: str, index: int, errors: list[str]) -> int | None:
    value = record.get(field)
    if not _is_nonnegative_int(value):
        errors.append(f"trace[{index}]: invalid service quantity '{field}'; expected a nonnegative integer")
        return None
    return value


def _scan_same_minute_event_order(trace: list[Any], errors: list[str]) -> None:
    """Enforce the contract rule that same-minute road events precede entries."""
    by_minute: dict[float, list[tuple[int, str]]] = defaultdict(list)
    for index, record in enumerate(trace):
        if not isinstance(record, dict) or not _valid_minute(record.get("minute")):
            continue
        record_type = record.get("type")
        if record_type == "road" and record.get("source") == "manual":
            continue  # The operator command follows the preceding committed clock advance.
        if isinstance(record_type, str) and record_type in {"road", "enter"}:
            by_minute[float(record["minute"])].append((index, record_type))
    for minute, records in by_minute.items():
        entry_positions = [index for index, kind in records if kind == "enter"]
        if not entry_positions:
            continue
        first_entry = min(entry_positions)
        if any(kind == "road" and index > first_entry for index, kind in records):
            errors.append(
                f"trace: road events at minute {_minute_text(minute)} must be ordered before entries"
            )


def validate(case: dict[str, Any], trace: list[dict[str, Any]]) -> dict[str, Any]:
    """Replay ``trace`` from scratch against a benchmarks_v2 ``case``.

    The returned legality, completion, and deadline fields are intentionally
    independent: ``valid`` describes trace legality, ``complete`` describes the
    final redistribution and stopped/empty fleet state, and ``deadline_ok``
    compares the replayed fleet makespan with the case deadline.

    Distance and time are derived solely from accepted edge entries. An entry
    commits the whole directed edge at the travel time and traffic factor in
    force at that entry minute; later road changes neither reprice nor cancel
    that traversal. A missing matching exit is illegal, but the committed entry
    price remains part of the replayed metrics.
    """
    errors: list[str] = []
    context = _read_case(case, errors)
    if not isinstance(trace, list):
        errors.append("trace: expected a list of trace records")
        trace = []

    edges = context["edges"]
    stations = context["stations"]
    trucks = context["trucks"]
    period = context["period"]

    inventory: dict[str, int] = {}
    for station_id, station in stations.items():
        available = station.get("available")
        inventory[station_id] = available if _is_nonnegative_int(available) else 0

    states: dict[str, dict[str, Any]] = {}
    for truck_id, truck in trucks.items():
        initial_load = truck.get("initial_load")
        states[truck_id] = {
            "node": truck.get("start_node_id"),
            "load": initial_load if _is_nonnegative_int(initial_load) else 0,
            "in_flight": None,
        }

    _scan_same_minute_event_order(trace, errors)

    closed: set[str] = set()
    factors = {edge_id: 1.0 for edge_id in edges}
    service_ids: set[str] = set()
    applied_closures: list[dict[str, Any]] = []
    distance_km = 0.0
    makespan = 0.0
    last_minute: float | None = None
    last_service_minute: float | None = None
    last_service_truck: str | None = None

    for index, record in enumerate(trace):
        if not isinstance(record, dict):
            errors.append(f"trace[{index}]: record must be an object")
            continue
        record_type = record.get("type")
        if not isinstance(record_type, str) or record_type not in {"enter", "exit", "service", "road"}:
            errors.append(f"trace[{index}]: unknown or missing record type")
            continue
        minute = _trace_minute(record, index, errors)
        if minute is None:
            continue

        if last_minute is not None and minute < last_minute - TIME_EPS:
            errors.append(
                f"trace[{index}]: trace is not chronological; minute {_minute_text(minute)} "
                f"follows {_minute_text(last_minute)}"
            )
        else:
            last_minute = minute if last_minute is None else max(last_minute, minute)

        if record_type == "road":
            kind = record.get("kind")
            if not isinstance(kind, str) or kind not in {"close", "open", "traffic"}:
                errors.append(f"trace[{index}]: road kind must be close, open, or traffic")
                continue
            edge_ids = record.get("edge_ids")
            if not isinstance(edge_ids, list) or not edge_ids:
                errors.append(f"trace[{index}]: edge_ids must be a nonempty list")
                continue
            factor = record.get("factor")
            factor_ok = _is_number(factor) and factor > 0
            if kind == "traffic" and not factor_ok:
                errors.append(f"trace[{index}]: traffic factor must be a positive finite number")
                continue
            if kind in {"close", "open"} and "factor" in record and not factor_ok:
                errors.append(f"trace[{index}]: factor must be a positive finite number when present")
            source = record.get("source")
            if source is not None and not isinstance(source, str):
                errors.append(f"trace[{index}]: source must be a string when present")
                source = None

            seen_in_record: set[str] = set()
            usable_edges: list[str] = []
            for edge_id in edge_ids:
                if not isinstance(edge_id, str) or not edge_id:
                    errors.append(f"trace[{index}]: edge id must be a nonempty string")
                    continue
                if edge_id in seen_in_record:
                    errors.append(f"trace[{index}]: duplicate edge id '{edge_id}' in road record")
                    continue
                seen_in_record.add(edge_id)
                if edge_id not in edges:
                    errors.append(f"trace[{index}]: unknown edge '{edge_id}' in road record")
                    continue
                usable_edges.append(edge_id)

            for edge_id in usable_edges:
                if kind == "close":
                    closed.add(edge_id)
                    applied_closures.append({"edge_id": edge_id, "minute": minute, "source": source})
                    if isinstance(source, str) and source.lower() == "scheduled":
                        scheduled_match = any(
                            edge_id in event["edge_ids"] and _time_equal(minute, event["minute"])
                            for event in context["scheduled"]
                        )
                        if not scheduled_match:
                            errors.append(
                                f"trace[{index}]: forged scheduled closure for edge '{edge_id}' "
                                f"at minute {_minute_text(minute)}"
                            )
                elif kind == "open":
                    closed.discard(edge_id)
                elif factor_ok:
                    factors[edge_id] = float(factor)
            continue

        truck_id = _string_field(record, "truck_id", index, errors)
        if truck_id is None:
            continue
        state = states.get(truck_id)
        if state is None:
            errors.append(f"trace[{index}]: unknown truck '{truck_id}'")
            continue

        if record_type in {"enter", "exit"}:
            edge_id = _string_field(record, "edge_id", index, errors)
            if edge_id is None:
                continue
            edge = edges.get(edge_id)
            if edge is None:
                errors.append(f"trace[{index}]: unknown edge '{edge_id}'")
                continue

        if record_type == "enter":
            if state["in_flight"] is not None:
                current = state["in_flight"]
                errors.append(
                    f"trace[{index}]: truck '{truck_id}' enters edge '{edge_id}' before exiting "
                    f"edge '{current['edge_id']}'"
                )
                continue
            if edge_id not in context["edge_ok"]:
                errors.append(f"trace[{index}]: edge '{edge_id}' is not a usable case edge")
                continue
            if edge_id in closed:
                errors.append(f"trace[{index}]: closed edge '{edge_id}' cannot be entered")
                continue
            if edge["from"] != state["node"]:
                errors.append(
                    f"trace[{index}]: edge '{edge_id}' does not start at truck '{truck_id}' "
                    f"current node '{state['node']}'"
                )
                continue
            base_minutes = edge["travel_minutes"][period]
            factor = factors.get(edge_id, 1.0)
            locked_minutes = float(base_minutes) * factor
            expected_exit = minute + locked_minutes
            if not math.isfinite(locked_minutes) or not math.isfinite(expected_exit):
                errors.append(
                    f"trace[{index}]: locked travel time for edge '{edge_id}' must remain finite"
                )
                continue
            state["in_flight"] = {
                "edge_id": edge_id,
                "to": edge["to"],
                "entered_at": minute,
                "expected_exit": expected_exit,
            }
            distance_km += float(edge["distance_km"])
            makespan = max(makespan, expected_exit)

        elif record_type == "exit":
            flight = state["in_flight"]
            if flight is None:
                errors.append(
                    f"trace[{index}]: exit on edge '{edge_id}' without a matching entry for truck '{truck_id}'"
                )
                continue
            if flight["edge_id"] != edge_id:
                errors.append(
                    f"trace[{index}]: exit edge '{edge_id}' does not match entered edge "
                    f"'{flight['edge_id']}' for truck '{truck_id}'"
                )
                continue
            expected = flight["expected_exit"]
            if not _time_equal(minute, expected):
                errors.append(
                    f"trace[{index}]: expected exit at minute {_minute_text(expected)} for edge "
                    f"'{edge_id}' using the travel time locked on entry; got {_minute_text(minute)}"
                )
            state["node"] = flight["to"]
            state["in_flight"] = None

        elif record_type == "service":
            station_id = _string_field(record, "station_id", index, errors)
            service_id = _string_field(record, "id", index, errors)
            pickup = _quantity(record, "pickup", index, errors)
            drop = _quantity(record, "drop", index, errors)
            if station_id is None or service_id is None or pickup is None or drop is None:
                continue

            if service_id in service_ids:
                errors.append(f"trace[{index}]: duplicate service id '{service_id}'")
            else:
                service_ids.add(service_id)

            if last_service_minute is not None and _time_equal(minute, last_service_minute):
                if last_service_truck is not None and truck_id < last_service_truck:
                    errors.append(
                        f"trace[{index}]: same-minute services are out of stable truck ID tie order; "
                        f"'{truck_id}' follows '{last_service_truck}'"
                    )
                elif last_service_truck is None or truck_id > last_service_truck:
                    last_service_truck = truck_id
            else:
                last_service_minute = minute
                last_service_truck = truck_id

            station = stations.get(station_id)
            if station is None:
                errors.append(f"trace[{index}]: unknown station '{station_id}'")
                continue
            if state["in_flight"] is not None:
                errors.append(f"trace[{index}]: truck '{truck_id}' services while in flight")
                continue
            if station.get("node_id") != state["node"]:
                errors.append(
                    f"trace[{index}]: station '{station_id}' is at node '{station.get('node_id')}', "
                    f"not truck '{truck_id}' current node '{state['node']}'"
                )
                continue

            load = int(state["load"])
            station_count = inventory.get(station_id, 0)
            if drop > load:
                errors.append(
                    f"trace[{index}]: insufficient truck load for drop {drop} by truck '{truck_id}' "
                    f"carrying {load}"
                )
                continue
            if pickup > station_count + drop:
                errors.append(
                    f"trace[{index}]: insufficient station inventory for pickup {pickup} at "
                    f"station '{station_id}'"
                )
                continue
            final_load = load - drop + pickup
            capacity = trucks[truck_id].get("capacity")
            capacity_limit = capacity if type(capacity) is int and capacity >= 0 else CAPACITY
            if final_load > capacity_limit:
                errors.append(
                    f"trace[{index}]: capacity exceeded for truck '{truck_id}': {final_load} > {capacity_limit}"
                )
                continue
            final_inventory = station_count + drop - pickup
            if final_inventory < 0:
                errors.append(f"trace[{index}]: negative station inventory at '{station_id}'")
                continue
            state["load"] = final_load
            inventory[station_id] = final_inventory
            makespan = max(makespan, minute)

    for truck_id, state in states.items():
        flight = state["in_flight"]
        if flight is not None:
            errors.append(
                f"trace: missing exit for truck '{truck_id}' on edge '{flight['edge_id']}' "
                f"entered at minute {_minute_text(flight['entered_at'])}"
            )

    remaining = 0
    for station_id, station in stations.items():
        target = station.get("target")
        if type(target) is int:
            remaining += max(0, target - inventory.get(station_id, 0))

    loads = {truck_id: int(state["load"]) for truck_id, state in states.items()}
    all_stopped = all(state["in_flight"] is None for state in states.values())
    complete = (all(inventory[sid] == s.get("target") for sid, s in stations.items())
                and all(load == 0 for load in loads.values()) and all_stopped)

    for event in context["scheduled"]:
        if complete and event["minute"] > (last_minute or 0) + TIME_EPS:
            continue  # The simulator finished before the future incident.
        for edge_id in event["edge_ids"]:
            matches = [
                closure
                for closure in applied_closures
                if closure["edge_id"] == edge_id and _time_equal(closure["minute"], event["minute"])
            ]
            scheduled_matches = [
                closure
                for closure in matches
                if not isinstance(closure.get("source"), str) or closure["source"].lower() != "manual"
            ]
            if not scheduled_matches:
                errors.append(
                    f"trace: missing scheduled closure for edge '{edge_id}' at minute "
                    f"{_minute_text(event['minute'])}"
                )
            elif len(scheduled_matches) > 1:
                errors.append(
                    f"trace: duplicate scheduled closure for edge '{edge_id}' at minute "
                    f"{_minute_text(event['minute'])}"
                )

    deadline_ok = makespan <= float(context["deadline"]) + TIME_EPS

    return {
        "valid": not errors,
        "complete": complete,
        "deadline_ok": deadline_ok,
        "errors": errors,
        "distance_km": distance_km,
        "makespan_minutes": makespan,
        "remaining": remaining,
        "inventory": inventory,
        "loads": loads,
    }


def _load_json(path: Path) -> Any:
    with path.open(encoding="utf-8-sig") as stream:
        return json.load(stream)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Independently replay a benchmarks_v2 execution trace. TRACE.json may be a raw "
            "trace list or an object containing a trace field. The JSON result is printed "
            "to stdout; exit status is 0 for a legal trace and 1 otherwise."
        )
    )
    parser.add_argument("case", type=Path, help="benchmark input case JSON file")
    parser.add_argument("trace", type=Path, help="execution trace JSON file, or full output containing trace")
    parser.add_argument("--compact", action="store_true", help="print compact single-line JSON")
    args = parser.parse_args(argv)

    try:
        case = _load_json(args.case)
        trace_payload = _load_json(args.trace)
    except (OSError, json.JSONDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    trace = trace_payload.get("trace") if isinstance(trace_payload, dict) else trace_payload
    result = validate(case, trace)
    if args.compact:
        print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
