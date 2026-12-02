"""Scenario validation and deterministic routing for Switchyard.

A* uses a straight-line bound scaled by the lowest edge cost per map kilometre.
Missing coordinates give a zero bound. Equal-cost paths use a stable edge-ID tie break.
"""

from __future__ import annotations

import copy
import heapq
import math
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple


PERIODS = ("morning", "daytime", "evening", "night")
WEIGHTS = ("time", "distance")


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_finite(value: Any) -> bool:
    if not _is_number(value):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _is_nonnegative_finite(value: Any) -> bool:
    return _is_finite(value) and value >= 0


def _is_integral(value: Any) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    if isinstance(value, int):
        return True
    return math.isfinite(value) and value.is_integer()


def _fail(message: str) -> None:
    raise ValueError(message)


def _require_mapping(value: Any, label: str) -> Mapping[str, Any]:
    if not isinstance(value, dict):
        _fail(f"{label} must be an object")
    return value


def _require_list(value: Any, label: str) -> List[Any]:
    if not isinstance(value, list):
        _fail(f"{label} must be a list")
    return value


def _require_id(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        _fail(f"{label} must be a nonempty string")
    return value


def _require_nonnegative(value: Any, label: str) -> None:
    if not _is_nonnegative_finite(value):
        _fail(f"{label} must be nonnegative and finite")


def _require_integral_quantity(value: Any, label: str) -> None:
    if not _is_integral(value) or value < 0:
        _fail(f"{label} must be a nonnegative integer quantity")


def validate_scenario(case: Mapping[str, Any]) -> None:
    """Validate a version-2 scenario, raising ValueError with a precise path.

    Validation is structural rather than reachability-based: disconnected or
    otherwise impossible stress cases are still valid inputs. Scooter totals
    include both station inventory and initial truck loads, because those loads
    are already part of the conserved fleet inventory.
    """
    _require_mapping(case, "case")

    if case.get("version") != 2:
        _fail("case.version must be 2")
    for key in ("id", "difficulty"):
        _require_id(case.get(key), f"case.{key}")

    period = case.get("period")
    if period not in PERIODS:
        _fail(f"case.period must be one of {', '.join(PERIODS)}")
    _require_nonnegative(case.get("deadline_minutes"), "case.deadline_minutes")
    if "seed" in case and not _is_integral(case.get("seed")):
        _fail("case.seed must be an integer when present")

    nodes = _require_list(case.get("nodes"), "case.nodes")
    edges = _require_list(case.get("edges"), "case.edges")
    stations = _require_list(case.get("stations"), "case.stations")
    trucks = _require_list(case.get("trucks"), "case.trucks")
    events = _require_list(case.get("events"), "case.events")
    if not nodes:
        _fail("case.nodes must contain at least one node")

    node_ids = set()
    for index, raw_node in enumerate(nodes):
        label = f"case.nodes[{index}]"
        node = _require_mapping(raw_node, label)
        node_id = _require_id(node.get("id"), f"{label}.id")
        if node_id in node_ids:
            _fail(f"duplicate node id {node_id!r}")
        node_ids.add(node_id)
        for coordinate in ("x_km", "y_km"):
            if coordinate in node and not _is_finite(node[coordinate]):
                _fail(f"{label}.{coordinate} must be finite")

    edge_ids = set()
    for index, raw_edge in enumerate(edges):
        label = f"case.edges[{index}]"
        edge = _require_mapping(raw_edge, label)
        edge_id = _require_id(edge.get("id"), f"{label}.id")
        if edge_id in edge_ids:
            _fail(f"duplicate edge id {edge_id!r}")
        edge_ids.add(edge_id)
        source = _require_id(edge.get("from"), f"{label}.from")
        target = _require_id(edge.get("to"), f"{label}.to")
        if source not in node_ids:
            _fail(f"{label}.from references unknown node {source!r}")
        if target not in node_ids:
            _fail(f"{label}.to references unknown node {target!r}")
        _require_nonnegative(edge.get("distance_km"), f"{label}.distance_km")
        travel = _require_mapping(edge.get("travel_minutes"), f"{label}.travel_minutes")
        for travel_period in PERIODS:
            if travel_period not in travel:
                _fail(f"{label}.travel_minutes.{travel_period} is required")
            _require_nonnegative(
                travel[travel_period], f"{label}.travel_minutes.{travel_period}"
            )

    station_ids = set()
    available_total = 0
    target_total = 0
    for index, raw_station in enumerate(stations):
        label = f"case.stations[{index}]"
        station = _require_mapping(raw_station, label)
        station_id = _require_id(station.get("id"), f"{label}.id")
        if station_id in station_ids:
            _fail(f"duplicate station id {station_id!r}")
        station_ids.add(station_id)
        node_id = _require_id(station.get("node_id"), f"{label}.node_id")
        if node_id not in node_ids:
            _fail(f"{label}.node_id references unknown node {node_id!r}")
        if "kind" in station:
            _require_id(station.get("kind"), f"{label}.kind")
        available = station.get("available")
        target = station.get("target")
        _require_integral_quantity(available, f"{label}.available")
        _require_integral_quantity(target, f"{label}.target")
        available_total += int(available)
        target_total += int(target)

    truck_ids = set()
    initial_load_total = 0
    for index, raw_truck in enumerate(trucks):
        label = f"case.trucks[{index}]"
        truck = _require_mapping(raw_truck, label)
        truck_id = _require_id(truck.get("id"), f"{label}.id")
        if truck_id in truck_ids:
            _fail(f"duplicate truck id {truck_id!r}")
        truck_ids.add(truck_id)
        start_node = _require_id(truck.get("start_node_id"), f"{label}.start_node_id")
        if start_node not in node_ids:
            _fail(f"{label}.start_node_id references unknown node {start_node!r}")
        capacity = truck.get("capacity")
        if not _is_integral(capacity) or capacity <= 0:
            _fail(f"{label}.capacity must be a positive integer")
        initial_load = truck.get("initial_load")
        _require_integral_quantity(initial_load, f"{label}.initial_load")
        if initial_load > capacity:
            _fail(f"{label}.initial_load exceeds capacity")
        initial_load_total += int(initial_load)

    for index, raw_event in enumerate(events):
        label = f"case.events[{index}]"
        event = _require_mapping(raw_event, label)
        _require_nonnegative(event.get("at_minute"), f"{label}.at_minute")
        event_edges = _require_list(event.get("edge_ids"), f"{label}.edge_ids")
        if not event_edges:
            _fail(f"{label}.edge_ids must not be empty")
        for edge_index, event_edge_id in enumerate(event_edges):
            edge_id = _require_id(event_edge_id, f"{label}.edge_ids[{edge_index}]")
            if edge_id not in edge_ids:
                _fail(f"{label}.edge_ids[{edge_index}] references unknown edge {edge_id!r}")

    if available_total + initial_load_total != target_total:
        _fail(
            "scooter conservation failed: station available plus initial truck loads "
            "must equal station targets"
        )


class Graph:
    """Directed weighted graph with mutable road state and per-instance caching.

    Public mutable state follows the contract: ``closed`` is a set of edge IDs
    and ``factors`` maps every edge ID to its current absolute traffic multiplier
    (initially 1.0). All mutations performed through ``update`` invalidate the
    instance-local shortest-path cache. No module-level cache is used, so road
    changes on one Graph cannot stale-match paths on another Graph.
    """

    def __init__(self, case: Mapping[str, Any]):
        validate_scenario(case)
        self.case = copy.deepcopy(dict(case))
        self.nodes: Dict[str, Mapping[str, Any]] = {
            node["id"]: copy.deepcopy(node) for node in self.case["nodes"]
        }
        self.edges: Dict[str, Mapping[str, Any]] = {
            edge["id"]: copy.deepcopy(edge) for edge in self.case["edges"]
        }
        self.closed = set()
        self.factors = {edge_id: 1.0 for edge_id in self.edges}
        self._adjacency: Dict[str, List[str]] = {node_id: [] for node_id in self.nodes}
        for edge_id, edge in self.edges.items():
            self._adjacency[edge["from"]].append(edge_id)
        for outgoing in self._adjacency.values():
            outgoing.sort()
        self._path_cache: Dict[Tuple[str, str, str, str], Tuple[Tuple[str, ...], float, float, Tuple[str, ...]]] = {}
        self._unreachable_cache = set()
        self._revision = 0
        self._coordinates = {n["id"]: (n["x_km"], n["y_km"]) for n in self.nodes.values()
                             if "x_km" in n and "y_km" in n}
        self._scales = {}
        self._bounds = {}

    def update(self, kind: str, edge_ids: Iterable[str], factor: float = 1.0) -> None:
        """Apply a close, open, or absolute traffic-factor update atomically."""
        if kind not in ("close", "open", "traffic"):
            _fail("update kind must be close, open, or traffic")
        if isinstance(edge_ids, str):
            _fail("edge_ids must be a non-string iterable of edge IDs")
        try:
            ids = list(edge_ids)
        except TypeError:
            _fail("edge_ids must be an iterable of edge IDs")
        if not ids:
            _fail("edge_ids must not be empty")
        for index, edge_id in enumerate(ids):
            _require_id(edge_id, f"edge_ids[{index}]")
            if edge_id not in self.edges:
                _fail(f"edge_ids[{index}] references unknown edge {edge_id!r}")
        if kind == "traffic":
            if not _is_nonnegative_finite(factor):
                _fail("traffic factor must be nonnegative and finite")
            numeric_factor = float(factor)

        if kind == "close":
            self.closed.update(ids)
        elif kind == "open":
            self.closed.difference_update(ids)
        else:
            for edge_id in ids:
                self.factors[edge_id] = numeric_factor
        self._invalidate_cache()

    def path(self, start: str, end: str, period: str, weight: str = "time") -> Optional[dict]:
        """Return the deterministic least-cost path or None when unreachable.

        ``weight='time'`` minimizes period travel minutes after applying current
        traffic factors. ``weight='distance'`` minimizes kilometers. In both
        cases the returned ``minutes`` is the actual period travel time under
        the current traffic factors, and ``distance_km`` is the actual length.
        ``expanded`` lists settled nodes in deterministic expansion order and
        includes the destination when a path is found. Repeated lookups for the
        same pair and road state are served from this instance's cache without
        sharing mutable result objects.
        """
        _require_id(start, "start")
        _require_id(end, "end")
        if start not in self.nodes:
            _fail(f"start references unknown node {start!r}")
        if end not in self.nodes:
            _fail(f"end references unknown node {end!r}")
        if period not in PERIODS:
            _fail(f"period must be one of {', '.join(PERIODS)}")
        if weight not in WEIGHTS:
            _fail("weight must be time or distance")

        key = (start, end, period, weight)
        if key in self._unreachable_cache:
            return None
        cached = self._path_cache.get(key)
        if cached is not None:
            return self._thaw(cached)

        edge_path, expanded = self._astar(start, end, period, weight)
        if edge_path is None:
            self._unreachable_cache.add(key)
            return None
        distance_km, minutes = self._measure(edge_path, period)
        frozen = (tuple(edge_path), distance_km, minutes, tuple(expanded))
        self._path_cache[key] = frozen
        return self._thaw(frozen)

    def _invalidate_cache(self) -> None:
        self._revision += 1
        self._path_cache.clear()
        self._unreachable_cache.clear()
        self._scales.clear()
        self._bounds.clear()

    @staticmethod
    def _thaw(frozen: Tuple[Tuple[str, ...], float, float, Tuple[str, ...]]) -> dict:
        edge_ids, distance_km, minutes, expanded = frozen
        return {
            "edge_ids": list(edge_ids),
            "distance_km": distance_km,
            "minutes": minutes,
            "expanded": list(expanded),
        }

    def _edge_cost(self, edge_id: str, period: str, weight: str) -> float:
        edge = self.edges[edge_id]
        if weight == "distance":
            return float(edge["distance_km"])
        return float(edge["travel_minutes"][period]) * self.factors.get(edge_id, 1.0)

    def _measure(self, edge_path: Sequence[str], period: str) -> Tuple[float, float]:
        distance_km = 0.0
        minutes = 0.0
        for edge_id in edge_path:
            edge = self.edges[edge_id]
            distance_km += float(edge["distance_km"])
            minutes += float(edge["travel_minutes"][period]) * self.factors.get(edge_id, 1.0)
        return distance_km, minutes

    def _lower_bounds(self, end: str, period: str, weight: str) -> dict:
        if len(self._coordinates) != len(self.nodes):
            return {}
        key = (period, weight)
        if key not in self._scales:
            rates = []
            for edge_id, edge in self.edges.items():
                span = math.dist(self._coordinates[edge["from"]], self._coordinates[edge["to"]])
                if span > 0:
                    rates.append(self._edge_cost(edge_id, period, weight) / span)
            self._scales[key] = min(rates, default=0.0)
        cache_key = (end, *key)
        if cache_key not in self._bounds:
            scale = self._scales[key]
            self._bounds[cache_key] = {
                node: scale * math.dist(xy, self._coordinates[end])
                for node, xy in self._coordinates.items()
            } if 0 < scale < math.inf else {}
        return self._bounds[cache_key]

    def _astar(
        self, start: str, end: str, period: str, weight: str
    ) -> Tuple[Optional[List[str]], List[str]]:
        if start == end:
            return [], [start]

        best: Dict[str, Tuple[float, Tuple[str, ...]]] = {start: (0.0, tuple())}
        bounds = self._lower_bounds(end, period, weight)
        queue = [(bounds.get(start, 0.0), tuple(), 0.0, start)]
        settled = set()
        expanded: List[str] = []

        while queue:
            _, edge_key, cost, node = heapq.heappop(queue)
            if node in settled:
                continue
            current = best.get(node)
            if current is None:
                continue
            if cost != current[0] or edge_key != current[1]:
                continue

            settled.add(node)
            expanded.append(node)
            if node == end:
                return list(edge_key), expanded

            for edge_id in self._adjacency.get(node, []):
                if edge_id in self.closed:
                    continue
                edge = self.edges[edge_id]
                target = edge["to"]
                if target in settled:
                    continue
                next_cost = cost + self._edge_cost(edge_id, period, weight)
                next_key = edge_key + (edge_id,)
                incumbent = best.get(target)
                if (
                    incumbent is None
                    or next_cost < incumbent[0]
                    or (next_cost == incumbent[0] and next_key < incumbent[1])
                ):
                    best[target] = (next_cost, next_key)
                    heapq.heappush(queue, (next_cost + bounds.get(target, 0.0), next_key, next_cost, target))
        return None, expanded
