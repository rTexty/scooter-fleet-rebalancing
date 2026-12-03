"""Scenario catalog, period profiles and strict input primitives for the dispatcher."""
from __future__ import annotations

import copy
import json
import math
from pathlib import Path
from typing import Any, Iterable, Mapping

PERIODS = ("morning", "daytime", "evening", "night")
PERIOD_DEADLINES = {
    "morning": 180,
    "daytime": 420,
    "evening": 300,
    "night": 540,
}
NEXT_PERIOD = {
    "morning": "daytime",
    "daytime": "evening",
    "evening": "night",
    "night": "morning",
}

class StartupError(RuntimeError):
    """A startup precondition failed with an operator-actionable cause."""


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON object key {key!r}")
        result[key] = value
    return result


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"non-finite JSON number {value} is not allowed")


def _loads_strict_json(text: str) -> Any:
    try:
        return json.loads(
            text,
            object_pairs_hook=_unique_object,
            parse_constant=_reject_json_constant,
        )
    except RecursionError as exc:
        raise ValueError("JSON is nested too deeply") from exc


def _is_finite_number(value: Any) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    if isinstance(value, int):
        return True
    return math.isfinite(value)


def _integral_value(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, int):
        return value
    if not math.isfinite(value) or not value.is_integer():
        return None
    return int(value)


MAX_ID_LENGTH = 128


def _nonempty_string(value: Any, max_length: int = MAX_ID_LENGTH) -> bool:
    return (
        isinstance(value, str)
        and bool(value)
        and len(value) <= max_length
        and not any(ord(character) < 32 or ord(character) == 127 for character in value)
    )


def load_scenarios(scenario_dir: str | Path) -> dict[str, dict[str, Any]]:
    """Load the allowlisted v2 scenario documents from one flat directory."""
    directory = Path(scenario_dir)
    if not directory.is_dir():
        raise StartupError(
            f"Scenario directory '{directory}' is missing. Add generated v2 JSON files "
            "under benchmarks/scenarios or integrate the benchmark worker output."
        )
    try:
        files = sorted(
            path for path in directory.iterdir()
            if path.is_file() and path.suffix.lower() == ".json"
        )
    except OSError as exc:
        raise StartupError(f"Cannot list scenario directory '{directory}': {exc}") from exc
    if not files:
        raise StartupError(
            f"No scenario JSON files found in '{directory}'. Run the benchmark "
            "generator or integrate benchmark scenarios before starting."
        )

    scenarios: dict[str, dict[str, Any]] = {}
    for path in files:
        try:
            raw_text = path.read_text(encoding="utf-8")
            document = _loads_strict_json(raw_text)
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            raise StartupError(f"Invalid scenario file '{path.name}': {exc}") from exc
        if not isinstance(document, dict):
            raise StartupError(f"Invalid scenario file '{path.name}': top level must be an object")

        scenario_id = document.get("id")
        if not _nonempty_string(scenario_id):
            raise StartupError(
                f"Invalid scenario file '{path.name}': id must be a nonempty string "
                f"of at most {MAX_ID_LENGTH} characters"
            )
        if scenario_id in scenarios:
            raise StartupError(
                f"Invalid scenario catalog: duplicate scenario id {scenario_id!r} in '{path.name}'"
            )
        for key in ("difficulty", "period"):
            if not _nonempty_string(document.get(key)):
                raise StartupError(
                    f"Invalid scenario file '{path.name}': {key} must be a nonempty string"
                )
        if document["period"] not in PERIODS:
            raise StartupError(
                f"Invalid scenario file '{path.name}': period must be one of "
                + ", ".join(PERIODS)
            )
        if document.get("version") != 2:
            raise StartupError(f"Invalid scenario file '{path.name}': version must be 2")
        deadline = document.get("deadline_minutes")
        if not _is_finite_number(deadline) or deadline < 0:
            raise StartupError(
                f"Invalid scenario file '{path.name}': deadline_minutes must be a nonnegative finite number"
            )
        seed = _integral_value(document.get("seed"))
        if seed is None or seed < 0:
            raise StartupError(
                f"Invalid scenario file '{path.name}': seed must be a nonnegative integer"
            )
        for key in ("nodes", "edges", "stations", "trucks", "events"):
            if not isinstance(document.get(key), list):
                raise StartupError(
                    f"Invalid scenario file '{path.name}': {key} must be a list"
                )
        scenarios[scenario_id] = document
    return scenarios


def choose_default_scenario(scenarios: Mapping[str, Mapping[str, Any]]) -> str:
    """Choose the required medium difficulty case when one is present."""
    ordered_ids = sorted(scenarios)
    medium_ids = [
        scenario_id for scenario_id in ordered_ids
        if scenarios[scenario_id].get("difficulty") == "medium"
    ]
    if not medium_ids:
        return ordered_ids[0]
    if "medium" in medium_ids:
        return "medium"
    return medium_ids[0]


def _valid_target(value: Any) -> int | None:
    quantity = _integral_value(value)
    if quantity is None or quantity < 0:
        return None
    return quantity


def _station_ids(case: Mapping[str, Any]) -> list[str]:
    stations = case.get("stations")
    if not isinstance(stations, list):
        return []
    return [station.get("id") for station in stations if isinstance(station, dict) and isinstance(station.get("id"), str)]


def _complete_top_level_profile(
    case: Mapping[str, Any], keys: Iterable[str], period: str
) -> dict[str, int] | None:
    station_ids = _station_ids(case)
    if not station_ids:
        return None
    for key in keys:
        profiles = case.get(key)
        if not isinstance(profiles, dict):
            continue
        profile = profiles.get(period)
        if not isinstance(profile, dict):
            continue
        converted: dict[str, int] = {}
        complete = True
        for station_id in station_ids:
            quantity = _valid_target(profile.get(station_id))
            if quantity is None:
                complete = False
                break
            converted[station_id] = quantity
        if complete:
            return converted
    return None


def _complete_station_profile(
    case: Mapping[str, Any], keys: Iterable[str], period: str
) -> dict[str, int] | None:
    stations = case.get("stations")
    if not isinstance(stations, list) or not stations:
        return None
    converted: dict[str, int] = {}
    for station in stations:
        if not isinstance(station, dict) or not isinstance(station.get("id"), str):
            return None
        station_id = station["id"]
        quantity = None
        for key in keys:
            profiles = station.get(key)
            if isinstance(profiles, dict) and period in profiles:
                quantity = _valid_target(profiles[period])
                break
        if quantity is None:
            return None
        converted[station_id] = quantity
    return converted


def _apply_target_profile(case: dict[str, Any], period: str) -> None:
    """Apply a complete authored target profile when the scenario provides one.

    ``target_profiles``/``period_targets``/``targets_by_period``/``targets`` are
    interpreted as targets for a run in the selected period. Explicitly named
    clock profiles (``clock_target_profiles`` or ``clock_targets``) instead use
    the next clock period, matching the operational meaning of a slot target.
    """
    direct_keys = ("target_profiles", "period_targets", "targets_by_period", "targets")
    clock_keys = ("clock_target_profiles", "time_target_profiles", "clock_targets")
    clock_period = NEXT_PERIOD[period]

    profile = _complete_top_level_profile(case, direct_keys, period)
    if profile is None:
        profile = _complete_top_level_profile(case, clock_keys, clock_period)
    if profile is None:
        profile = _complete_station_profile(case, direct_keys, period)
    if profile is None:
        profile = _complete_station_profile(case, clock_keys, clock_period)
    if profile is None:
        return

    for station in case.get("stations", []):
        station_id = station.get("id")
        if station_id in profile:
            station["target"] = profile[station_id]


def _deadline_from_profile(case: Mapping[str, Any], period: str) -> float | int | None:
    for key in ("period_deadlines", "deadline_profiles", "deadlines_by_period"):
        profiles = case.get(key)
        if not isinstance(profiles, dict) or period not in profiles:
            continue
        value = profiles[period]
        if _is_finite_number(value) and value >= 0:
            return value
    return None


def resize_geographic_fleet(case: Mapping[str, Any], count: int) -> dict[str, Any]:
    """Size a fresh geographic plan. Benchmark inputs and executed stock stay separate."""
    if type(count) is not int or not 2 <= count <= 12:
        raise ValueError("Fleet size must be a whole number from 2 to 12")
    if not case.get("geography") or any(t["initial_load"] for t in case["trucks"]):
        raise ValueError("Fleet sizing requires a geographic plan with initially empty trucks")
    trucks = list(case["trucks"][:count])
    occupied = {t["start_node_id"] for t in trucks}
    # Put additional vehicles at different service points, prioritising surplus stock.
    stations = sorted(case["stations"], key=lambda s: s["target"] - s["available"])
    candidates = [s["node_id"] for s in stations] + [n["id"] for n in case["nodes"]]
    for node in candidates:
        if len(trucks) == count:
            break
        if node not in occupied:
            trucks.append({"id": f"van_{len(trucks) + 1:02d}", "start_node_id": node, "capacity": 10, "initial_load": 0})
            occupied.add(node)
    if len(trucks) != count:
        raise ValueError("There are too few distinct starting junctions for this fleet")
    return {**case, "trucks": trucks}


def prepare_case(case: Mapping[str, Any], period: str | None = None) -> dict[str, Any]:
    """Deep-copy a scenario and apply the optional period override."""
    prepared = copy.deepcopy(dict(case))
    if period is None:
        return prepared

    original_period = prepared.get("period")
    prepared["period"] = period
    deadline = _deadline_from_profile(prepared, period)
    if deadline is None and period != original_period:
        deadline = PERIOD_DEADLINES[period]
    if deadline is not None:
        prepared["deadline_minutes"] = deadline
    _apply_target_profile(prepared, period)
    return prepared
