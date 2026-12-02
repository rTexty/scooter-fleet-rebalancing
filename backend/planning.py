"""Fleet planning state and cached time/distance leg selection."""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, Iterable, List, Mapping, Optional, Tuple


@dataclass(frozen=True)
class _Op:
    station_id: str
    qty: int


@dataclass(frozen=True)
class _Leg:
    edge_ids: Tuple[str, ...]
    distance_km: float
    minutes: float


@dataclass
class _Evaluation:
    solution: Dict[str, Tuple[_Op, ...]]
    routes: List[dict]
    unassigned: int
    lateness: float
    distance: float
    makespan: float
    objective: Tuple[int, float, float, float]


class _Context:
    def __init__(self, case: dict, graph, inventory: Mapping[str, int], vehicles: Mapping[str, dict]):
        self.case = case
        self.graph = graph
        self.period = case.get("period", "daytime")
        deadline = case.get("deadline_minutes", math.inf)
        self.deadline = math.inf if deadline is None else float(deadline)
        self.station_node = {
            str(station["id"]): str(station["node_id"])
            for station in case.get("stations", [])
        }
        self.supply: Dict[str, int] = {}
        self.demand: Dict[str, int] = {}
        for station in case.get("stations", []):
            station_id = str(station["id"])
            available = int(round(float(inventory.get(station_id, station.get("available", 0)))))
            target = int(round(float(station.get("target", 0))))
            excess = max(0, available - target)
            deficit = max(0, target - available)
            if excess:
                self.supply[station_id] = excess
            if deficit:
                self.demand[station_id] = deficit

        truck_capacity = {
            str(truck["id"]): int(round(float(truck.get("capacity", 10))))
            for truck in case.get("trucks", [])
            if "id" in truck
        }
        self.vehicles: Dict[str, dict] = {}
        for vehicle_id in sorted(str(key) for key in vehicles):
            raw = vehicles[vehicle_id]
            capacity = int(round(float(raw.get("capacity", truck_capacity.get(vehicle_id, 10)))))
            self.vehicles[vehicle_id] = {
                "node": str(raw["node"]),
                "load": max(0, int(round(float(raw.get("load", 0))))),
                "ready": float(raw.get("ready", 0.0)),
                "capacity": max(1, capacity),
            }
        self.vehicle_ids = sorted(self.vehicles)
        self._path_cache: Dict[Tuple[str, str], List[Optional[_Leg]]] = {}
        self.expanded: List[str] = []
        self._expanded_seen = set()

    def _record_expanded(self, nodes: Iterable[str]) -> None:
        for node in nodes or []:
            node_id = str(node)
            if node_id not in self._expanded_seen:
                self._expanded_seen.add(node_id)
                self.expanded.append(node_id)

    def _raw_paths(self, start: str, end: str) -> List[Optional[_Leg]]:
        key = (start, end)
        if key in self._path_cache:
            return self._path_cache[key]
        if start == end:
            empty = _Leg((), 0.0, 0.0)
            self._path_cache[key] = [empty, empty]
            return self._path_cache[key]
        found: List[Optional[_Leg]] = []
        for weight in ("time", "distance"):
            path = self.graph.path(start, end, self.period, weight=weight)
            if path is None:
                found.append(None)
                continue
            self._record_expanded(path.get("expanded", []))
            found.append(
                _Leg(
                    tuple(str(edge_id) for edge_id in path.get("edge_ids", [])),
                    float(path.get("distance_km", 0.0)),
                    float(path.get("minutes", 0.0)),
                )
            )
        self._path_cache[key] = found
        return found

    def choose_leg(self, start: str, end: str, minute: float, prefer_time: bool = False) -> Optional[_Leg]:
        if start == end:
            return _Leg((), 0.0, 0.0)
        choices = []
        seen = set()
        for leg in self._raw_paths(start, end):
            if leg is None or leg.edge_ids in seen:
                continue
            seen.add(leg.edge_ids)
            choices.append(leg)
        if not choices:
            return None

        def choice_key(leg: _Leg):
            arrival = minute + leg.minutes
            lateness = max(0.0, arrival - self.deadline)
            if prefer_time:
                return (
                    round(lateness, 9),
                    round(leg.minutes, 9),
                    round(leg.distance_km, 9),
                    leg.edge_ids,
                )
            return (
                round(lateness, 9),
                round(leg.distance_km, 9),
                round(leg.minutes, 9),
                leg.edge_ids,
            )

        return min(choices, key=choice_key)

    def reachable(self, start: str, end: str) -> bool:
        if start == end:
            return True
        return any(leg is not None for leg in self._raw_paths(start, end))
