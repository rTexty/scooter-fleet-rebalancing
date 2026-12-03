"""Discrete-event fleet execution for Switchyard scenarios."""

from __future__ import annotations

import copy
import math
import time
from functools import partial
from numbers import Real
from typing import Any


EPSILON = 1e-9


class Simulation:
    """Execute a scenario against the contract graph and solver interfaces."""

    def __init__(self, case: dict[str, Any], algorithm: str = "hill", seed: int = 0, budget: float = 60,
                 *, balance_workload: bool = False):
        self.case = copy.deepcopy(case)
        self.algorithm = algorithm
        self.seed = seed
        self.budget = budget
        self.period = self.case.get("period", "daytime")
        self.deadline = float(self.case.get("deadline_minutes", 0.0))

        from backend.graph import Graph
        from backend.solver import plan

        self.graph = Graph(self.case)
        self._planner = partial(plan, balance_workload=True) if balance_workload else plan

        self.stations = {station["id"]: copy.deepcopy(station) for station in self.case.get("stations", [])}
        self.inventory = {station_id: station.get("available", 0) for station_id, station in self.stations.items()}
        self.targets = {station_id: station.get("target", 0) for station_id, station in self.stations.items()}
        self._trucks: dict[str, dict[str, Any]] = {}
        for truck in self.case.get("trucks", []):
            capacity = truck.get("capacity", 10)
            self._trucks[truck["id"]] = {
                "id": truck["id"],
                "node": truck["start_node_id"],
                "load": truck.get("initial_load", 0),
                "capacity": capacity,
                "edge_id": None,
                "edge_from": None,
                "edge_to": None,
                "entered_at": None,
                "exit_at": None,
            }

        self.minute = 0.0
        self.trace: list[dict[str, Any]] = []
        self.incidents: list[dict[str, Any]] = []
        self._routes: dict[str, list[dict[str, Any]]] = {}
        self._blocked: dict[str, str] = {}
        self._infeasible: dict[str, str] = {}
        self._finish_times = {truck_id: 0.0 for truck_id in self._trucks}
        self._actual_distance = 0.0
        self._service_sequence = 0
        self._started = False
        self._terminal = False
        self._completion_minute: float | None = None
        self._inspector = {
            "algorithm": self.algorithm,
            "latency_ms": 0.0,
            "history": [],
            "expanded": [],
            "unassigned": 0,
        }

        self._scheduled_events = []
        for index, event in enumerate(self.case.get("events", []) or []):
            item = copy.deepcopy(event)
            item["at_minute"] = float(item.get("at_minute", 0.0))
            item["kind"] = item.get("kind", "close")
            item["edge_ids"] = list(item.get("edge_ids", []))
            item["factor"] = item.get("factor", 1.0)
            item["_order"] = index
            self._scheduled_events.append(item)
        self._scheduled_events.sort(key=lambda item: (item["at_minute"], item["_order"]))
        for item in self._scheduled_events:
            item.pop("_order", None)
        self._next_event_index = 0

        self._apply_scheduled_through(0.0, respond=False)
        result, latency_ms = self._invoke_planner()
        self._accept_plan(result, latency_ms)

    def step(self, minutes: float) -> dict[str, Any]:
        if not isinstance(minutes, Real) or isinstance(minutes, bool) or not math.isfinite(float(minutes)):
            raise ValueError("minutes must be a finite number")
        if float(minutes) < -EPSILON:
            raise ValueError("minutes must be nonnegative")
        if self._terminal and not self._has_pending_events():
            return self.snapshot()
        target = self.minute + max(0.0, float(minutes))
        self._advance_to(target)
        return self.snapshot()

    def event(self, kind: str, edge_ids: list[str], factor: float = 1.0) -> dict[str, Any]:
        if kind not in {"close", "open", "traffic"}:
            raise ValueError("kind must be close, open or traffic")
        if isinstance(edge_ids, str) or not edge_ids:
            raise ValueError("edge_ids must be a nonempty list")
        edge_list = list(edge_ids)
        if not all(isinstance(edge_id, str) for edge_id in edge_list):
            raise ValueError("edge_ids must contain strings")
        if not isinstance(factor, Real) or isinstance(factor, bool) or not math.isfinite(float(factor)) or float(factor) <= 0:
            raise ValueError("factor must be a positive finite number")

        if self._terminal:
            self._apply_road_event(kind, edge_list, float(factor), respond=False, source="manual")
            return self.snapshot()

        self._apply_road_event(kind, edge_list, float(factor), respond=True, source="manual")
        self._settle_and_process_zero()
        return self.snapshot()

    def run(self) -> dict[str, Any]:
        if self._terminal and not self._has_pending_events():
            return self.snapshot()
        self._settle_and_process_zero()
        iterations = 0
        while True:
            if self._terminal and not self._has_pending_events():
                break
            next_times = []
            if self._has_pending_events():
                next_times.append(self._scheduled_events[self._next_event_index]["at_minute"])
            exit_times = [state["exit_at"] for state in self._trucks.values() if state["edge_id"] is not None]
            if exit_times:
                next_times.append(min(exit_times))
            if not next_times:
                break
            before = (self.minute, self._next_event_index, len(self.trace))
            self._advance_to(max(self.minute, min(next_times)))
            iterations += 1
            if iterations > 100000:
                raise RuntimeError("simulation exceeded the discrete-event safety limit")
            after = (self.minute, self._next_event_index, len(self.trace))
            if after == before and not self._terminal:
                break
        return self.snapshot()

    def snapshot(self) -> dict[str, Any]:
        projection = self._projected_totals(self._routes)
        actual_makespan = max(self._finish_times.values(), default=0.0)
        vehicles = self._vehicles_snapshot()
        distance_ahead_on_occupied_roads = sum(
            self._edges()[v["edge_id"]]["distance_km"] * (1 - v["progress"])
            for v in vehicles if v["edge_id"] is not None
        )
        metrics = {
            "distance_km": self._actual_distance,
            "traveled_km": max(0.0, self._actual_distance - distance_ahead_on_occupied_roads),
            "makespan_minutes": actual_makespan,
            "remaining": self._remaining(),
            "balanced": sum(self.inventory[sid] == target for sid, target in self.targets.items()),
            "utilization": self._utilization(),
            "deadline_ok": self._deadline_ok(),
            "planned_distance_km": projection["distance_km"],
            "planned_makespan_minutes": projection["makespan_minutes"],
        }
        return {
            "scenario": copy.deepcopy(self.case),
            "algorithm": self.algorithm,
            "minute": self.minute,
            "status": self._status(),
            "inventory": copy.deepcopy(self.inventory),
            "vehicles": vehicles,
            "routes": self._routes_list(self._routes),
            "trace": copy.deepcopy(self.trace),
            "closed": sorted(self._closed_edges()),
            "traffic": {edge_id: self._factors()[edge_id] for edge_id in sorted(self._factors())},
            "metrics": metrics,
            "inspector": copy.deepcopy(self._inspector),
            "incidents": copy.deepcopy(self.incidents),
        }

    def _invoke_planner(self) -> tuple[dict[str, Any], float]:
        started = time.perf_counter()
        result = self._planner(
            self.case,
            self.graph,
            copy.deepcopy(self.inventory),
            self._solver_vehicles(),
            algorithm=self.algorithm,
            seed=self.seed,
            budget=self.budget,
        )
        latency_ms = (time.perf_counter() - started) * 1000.0
        if not isinstance(result, dict):
            raise ValueError("planner must return a dictionary")
        return result, latency_ms

    def _accept_plan(self, result: dict[str, Any], latency_ms: float) -> None:
        self._routes = self._routes_to_map(result.get("routes", []))
        self._blocked.clear()
        self._infeasible.clear()
        inspector = copy.deepcopy(result.get("inspector") or {})
        inspector.setdefault("algorithm", self.algorithm)
        inspector.setdefault("latency_ms", latency_ms)
        inspector.setdefault("history", [])
        inspector.setdefault("expanded", [])
        inspector.setdefault("unassigned", 0)
        self._inspector = inspector

    def _solver_vehicles(self) -> dict[str, dict[str, Any]]:
        vehicles = {}
        for truck_id in sorted(self._trucks):
            state = self._trucks[truck_id]
            anchor_node, ready = self._decision_anchor(truck_id)
            vehicles[truck_id] = {"node": anchor_node, "load": state["load"], "ready": ready}
        return vehicles

    def _decision_anchor(self, truck_id: str) -> tuple[str, float]:
        state = self._trucks[truck_id]
        if state["edge_id"] is not None:
            return state["edge_to"], float(state["exit_at"])
        return state["node"], self.minute

    @staticmethod
    def _routes_to_map(routes: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
        route_map: dict[str, list[dict[str, Any]]] = {}
        for route in routes or []:
            truck_id = route.get("truck_id")
            if truck_id is None:
                continue
            stops = route_map.setdefault(truck_id, [])
            for stop in route.get("stops", []) or []:
                normalized = copy.deepcopy(stop)
                normalized["station_id"] = normalized.get("station_id")
                normalized["pickup"] = normalized.get("pickup", 0)
                normalized["drop"] = normalized.get("drop", 0)
                normalized["edge_ids"] = list(normalized.get("edge_ids", []))
                stops.append(normalized)
        return route_map

    def _routes_list(self, route_map: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
        return [
            {"truck_id": truck_id, "stops": copy.deepcopy(route_map[truck_id])}
            for truck_id in sorted(route_map)
            if route_map[truck_id]
        ]

    def _advance_to(self, target: float) -> None:
        if self._terminal and not self._has_pending_events():
            return
        if target < self.minute - EPSILON:
            raise ValueError("cannot step backwards")
        target = max(target, self.minute)
        self._settle_and_process_zero()
        iterations = 0
        while True:
            if self._terminal and not self._has_pending_events():
                break
            candidate_times = []
            if self._has_pending_events():
                candidate_times.append(self._scheduled_events[self._next_event_index]["at_minute"])
            exit_times = [state["exit_at"] for state in self._trucks.values() if state["edge_id"] is not None]
            if exit_times:
                candidate_times.append(min(exit_times))
            due_times = [value for value in candidate_times if value <= target + EPSILON]
            if not due_times:
                break
            boundary = max(self.minute, min(due_times))
            self.minute = boundary
            self._apply_scheduled_through(boundary, respond=not self._terminal)
            self._process_exits_at(boundary)
            self._settle_and_process_zero()
            iterations += 1
            if iterations > 100000:
                raise RuntimeError("simulation exceeded the discrete-event safety limit")
        if not self._terminal or self._has_pending_events():
            self.minute = target

    def _has_pending_events(self) -> bool:
        return self._next_event_index < len(self._scheduled_events)

    def _apply_scheduled_through(self, minute: float, respond: bool) -> None:
        while self._next_event_index < len(self._scheduled_events):
            event = self._scheduled_events[self._next_event_index]
            if event["at_minute"] > minute + EPSILON:
                break
            self._next_event_index += 1
            self._apply_road_event(event["kind"], event["edge_ids"], float(event.get("factor", 1.0)), respond=respond, source="scheduled")

    def _apply_road_event(self, kind: str, edge_ids: list[str], factor: float, respond: bool, source: str = "manual") -> None:
        edge_list = list(edge_ids)
        old_routes = copy.deepcopy(self._routes)
        old_projection = self._projected_totals(old_routes)
        self.graph.update(kind, edge_list, factor=factor)
        record = {
            "type": "road",
            "source": source,
            "kind": kind,
            "edge_ids": edge_list,
            "factor": factor,
            "minute": self.minute,
        }
        self.trace.append(record)
        if respond:
            self._respond_to_road_event(kind, edge_list, old_routes, old_projection)

    def _respond_to_road_event(
        self,
        kind: str,
        edge_ids: list[str],
        old_routes: dict[str, list[dict[str, Any]]],
        old_projection: dict[str, float],
    ) -> None:
        started = time.perf_counter()
        event_edges = set(edge_ids)
        affected = any(
            event_edges.intersection(stop.get("edge_ids", []))
            for stops in self._routes.values()
            for stop in stops
        )
        needs_global = bool(self._blocked or self._infeasible)
        projection = self._projected_totals(self._routes)
        needs_work = self._needs_work()
        stalled = needs_work and not any(state["edge_id"] is not None for state in self._trucks.values())
        late = projection["makespan_minutes"] > self.deadline + EPSILON
        should_replan = needs_global or affected or stalled or (kind in {"open", "traffic"} and late) or (kind == "open" and needs_work)
        mode = "none"
        local_candidate = None

        if should_replan and kind in {"close", "traffic"} and not needs_global:
            local_candidate = self._try_local_repair(event_edges)
            if local_candidate is not None:
                local_projection = self._projected_totals(local_candidate)
                if local_projection["makespan_minutes"] <= self.deadline + EPSILON:
                    self._routes = local_candidate
                    self._blocked.clear()
                    mode = "local"

        if should_replan and mode == "none":
            try:
                result, latency_ms = self._invoke_planner()
                self._accept_plan(result, latency_ms)
                mode = "global"
            except Exception:
                if local_candidate is not None:
                    self._routes = local_candidate
                    self._blocked.clear()
                    mode = "local"
                else:
                    mode = "failed"

        latency = (time.perf_counter() - started) * 1000.0
        new_projection = self._projected_totals(self._routes)
        delta_km = new_projection["distance_km"] - old_projection["distance_km"]
        delta_minutes = new_projection["makespan_minutes"] - old_projection["makespan_minutes"]
        self.incidents.append({
            "minute": self.minute,
            "kind": kind,
            "edge_ids": list(edge_ids),
            "latency_ms": latency,
            "mode": mode,
            "old_routes": self._routes_list(old_routes),
            "new_routes": self._routes_list(self._routes),
            "delta_km": 0.0 if abs(delta_km) < EPSILON else delta_km,
            "delta_minutes": 0.0 if abs(delta_minutes) < EPSILON else delta_minutes,
        })

    def _try_local_repair(self, event_edges: set[str]) -> dict[str, list[dict[str, Any]]] | None:
        repaired = copy.deepcopy(self._routes)
        touched = False
        for truck_id in sorted(repaired):
            cursor, _ready = self._decision_anchor(truck_id)
            for stop in repaired[truck_id]:
                station = self.stations.get(stop.get("station_id"))
                if station is None:
                    return None
                target_node = station["node_id"]
                edge_ids = list(stop.get("edge_ids", []))
                valid = self._leg_valid(cursor, edge_ids, target_node)
                if event_edges.intersection(edge_ids) or not valid:
                    touched = True
                    try:
                        path = self._path_between(cursor, target_node)
                    except Exception:
                        return None
                    if path is None:
                        return None
                    new_edge_ids = list(path.get("edge_ids", []))
                    if not self._leg_valid(cursor, new_edge_ids, target_node):
                        return None
                    stop["edge_ids"] = new_edge_ids
                cursor = target_node
        return repaired if touched else None

    def _path_between(self, start: str, end: str) -> dict[str, Any] | None:
        if start == end:
            return {"edge_ids": [], "distance_km": 0.0, "minutes": 0.0, "expanded": [start]}
        return self.graph.path(start, end, self.period, weight="time")

    def _leg_valid(self, start: str, edge_ids: list[str], target: str) -> bool:
        node = start
        for edge_id in edge_ids:
            edge = self._edges().get(edge_id)
            if edge is None or edge.get("from") != node or edge_id in self._closed_edges():
                return False
            node = edge.get("to")
        return node == target

    def _settle_and_process_zero(self) -> None:
        if self._terminal:
            return
        self._started = True
        for _ in range(10000):
            self._settle_idle_trucks()
            if not any(
                state["edge_id"] is not None and float(state["exit_at"]) <= self.minute + EPSILON
                for state in self._trucks.values()
            ):
                break
            self._process_exits_at(self.minute)
        else:
            raise RuntimeError("zero-duration event cascade exceeded the safety limit")
        self._update_terminal_if_complete()

    def _settle_idle_trucks(self) -> None:
        for truck_id in sorted(self._trucks):
            if truck_id in self._infeasible or truck_id in self._blocked:
                continue
            state = self._trucks[truck_id]
            if state["edge_id"] is not None:
                continue
            stops = self._routes.get(truck_id, [])
            while state["edge_id"] is None and stops:
                stop = stops[0]
                station = self.stations.get(stop.get("station_id"))
                if station is None:
                    self._blocked[truck_id] = "unknown-station"
                    break
                target_node = station["node_id"]
                edge_ids = stop.get("edge_ids", [])
                if not edge_ids:
                    if state["node"] != target_node:
                        self._blocked[truck_id] = "unreachable"
                        break
                    if not self._perform_service(truck_id, stop):
                        break
                    stops.pop(0)
                    continue
                edge_id = edge_ids[0]
                edge = self._edges().get(edge_id)
                if edge is None or edge.get("from") != state["node"]:
                    self._blocked[truck_id] = "invalid-path"
                    break
                if edge_id in self._closed_edges():
                    self._blocked[truck_id] = "closed"
                    break
                edge_ids.pop(0)
                cost = self._edge_minutes(edge_id)
                state["edge_id"] = edge_id
                state["edge_from"] = edge.get("from")
                state["edge_to"] = edge.get("to")
                state["entered_at"] = self.minute
                state["exit_at"] = self.minute + cost
                self._actual_distance += float(edge.get("distance_km", 0.0))
                self._finish_times[truck_id] = max(self._finish_times[truck_id], float(state["exit_at"]))
                self.trace.append({"type": "enter", "truck_id": truck_id, "edge_id": edge_id, "minute": self.minute})
                if cost <= EPSILON:
                    self._finish_edge(truck_id, state, self.minute)

    def _perform_service(self, truck_id: str, stop: dict[str, Any]) -> bool:
        state = self._trucks[truck_id]
        station_id = stop["station_id"]
        pickup = stop.get("pickup", 0)
        drop = stop.get("drop", 0)
        if not self._nonnegative_number(pickup) or not self._nonnegative_number(drop):
            self._infeasible[truck_id] = "invalid-service-quantity"
            return False
        stock = self.inventory.get(station_id, 0)
        if drop > state["load"] + EPSILON or pickup > stock + drop + EPSILON:
            self._infeasible[truck_id] = "insufficient-stock-or-load"
            return False
        new_load = state["load"] - drop + pickup
        if new_load > state["capacity"] + EPSILON:
            self._infeasible[truck_id] = "capacity-exceeded"
            return False
        self.inventory[station_id] = stock + drop - pickup
        state["load"] = new_load
        self._service_sequence += 1
        self.trace.append({
            "type": "service",
            "truck_id": truck_id,
            "station_id": station_id,
            "pickup": pickup,
            "drop": drop,
            "minute": self.minute,
            "id": f"svc-{self._service_sequence}",
        })
        self._finish_times[truck_id] = max(self._finish_times[truck_id], self.minute)
        return True

    @staticmethod
    def _nonnegative_number(value: Any) -> bool:
        return (
            isinstance(value, Real)
            and not isinstance(value, bool)
            and math.isfinite(float(value))
            and value >= 0
            and float(value).is_integer()
        )

    def _process_exits_at(self, minute: float) -> None:
        for truck_id in sorted(self._trucks):
            state = self._trucks[truck_id]
            if state["edge_id"] is None or float(state["exit_at"]) > minute + EPSILON:
                continue
            self._finish_edge(truck_id, state, minute)

    def _finish_edge(self, truck_id: str, state: dict[str, Any], minute: float) -> None:
        edge_id = state["edge_id"]
        self.trace.append({"type": "exit", "truck_id": truck_id, "edge_id": edge_id, "minute": minute})
        state["node"] = state["edge_to"]
        state["edge_id"] = None
        state["edge_from"] = None
        state["edge_to"] = None
        state["entered_at"] = None
        state["exit_at"] = None
        self._finish_times[truck_id] = max(self._finish_times[truck_id], minute)

    def _update_terminal_if_complete(self) -> None:
        if self._terminal:
            return
        if not self._balanced():
            return
        if any(abs(state["load"]) > EPSILON for state in self._trucks.values()):
            return
        if any(state["edge_id"] is not None for state in self._trucks.values()):
            return
        if any(self._routes.get(truck_id) for truck_id in self._trucks):
            return
        self._terminal = True
        self._completion_minute = self.minute

    def _projected_totals(self, route_map: dict[str, list[dict[str, Any]]]) -> dict[str, float]:
        extra_distance = 0.0
        finish_candidates = list(self._finish_times.values())
        for truck_id in sorted(self._trucks):
            state = self._trucks[truck_id]
            has_work = False
            if state["edge_id"] is not None:
                cursor = state["edge_to"]
                clock = float(state["exit_at"])
                has_work = True
            else:
                cursor = state["node"]
                clock = self.minute
            stops = route_map.get(truck_id, [])
            if stops:
                has_work = True
            feasible = True
            for stop in stops:
                station = self.stations.get(stop.get("station_id"))
                if station is None:
                    feasible = False
                    break
                target_node = station["node_id"]
                for edge_id in stop.get("edge_ids", []):
                    edge = self._edges().get(edge_id)
                    if edge is None or edge.get("from") != cursor or edge_id in self._closed_edges():
                        feasible = False
                        break
                    clock += self._edge_minutes(edge_id)
                    extra_distance += float(edge.get("distance_km", 0.0))
                    cursor = edge.get("to")
                if not feasible or cursor != target_node:
                    feasible = False
                    break
                cursor = target_node
            if has_work:
                finish_candidates.append(clock)
        return {
            "distance_km": self._actual_distance + extra_distance,
            "makespan_minutes": max(finish_candidates, default=0.0),
        }

    def _edge_minutes(self, edge_id: str) -> float:
        edge = self._edges()[edge_id]
        base = float(edge["travel_minutes"][self.period])
        return base * float(self._factors().get(edge_id, 1.0))

    def _edges(self) -> dict[str, dict[str, Any]]:
        return getattr(self.graph, "edges", {})

    def _closed_edges(self) -> set[str]:
        return set(getattr(self.graph, "closed", set()))

    def _factors(self) -> dict[str, float]:
        return getattr(self.graph, "factors", {})

    def _remaining(self) -> float:
        return sum(max(0, self.targets[station_id] - self.inventory.get(station_id, 0)) for station_id in self.targets)

    def _balanced(self) -> bool:
        return all(abs(self.inventory.get(station_id, 0) - target) <= 1e-7 for station_id, target in self.targets.items())

    def _utilization(self) -> float:
        if not self._trucks:
            return 0.0
        values = []
        for state in self._trucks.values():
            capacity = float(state["capacity"])
            values.append(0.0 if capacity <= 0 else min(1.0, max(0.0, float(state["load"]) / capacity)))
        return sum(values) / len(values)

    def _needs_work(self) -> bool:
        return (
            self._remaining() > EPSILON
            or any(state["load"] > EPSILON for state in self._trucks.values())
            or any(self._routes.get(truck_id) for truck_id in self._trucks)
            or bool(self._blocked or self._infeasible)
        )

    def _deadline_ok(self) -> bool:
        return max(self._finish_times.values(), default=0.0) <= self.deadline + EPSILON

    def _status(self) -> str:
        if self._terminal:
            return "complete" if float(self._completion_minute or 0.0) <= self.deadline + EPSILON else "late"
        if not self._started:
            return "ready"
        if any(state["edge_id"] is not None for state in self._trucks.values()):
            return "running"
        return "incomplete"

    def _vehicles_snapshot(self) -> list[dict[str, Any]]:
        vehicles = []
        for truck_id in sorted(self._trucks):
            state = self._trucks[truck_id]
            edge_id = state["edge_id"]
            if edge_id is None:
                node = state["node"]
                progress = 0.0
                eta = None
            else:
                node = state["edge_from"]
                entered = float(state["entered_at"])
                exit_at = float(state["exit_at"])
                duration = exit_at - entered
                progress = 1.0 if duration <= EPSILON else min(1.0, max(0.0, (self.minute - entered) / duration))
                eta = exit_at
            stops = self._routes.get(truck_id, [])
            destination_eta = None
            if stops:
                destination_eta = (eta if eta is not None else self.minute) + sum(
                    self._edge_minutes(eid) for eid in stops[0].get("edge_ids", [])
                )
            vehicles.append({
                "id": truck_id,
                "node": node,
                "load": state["load"],
                "edge_id": edge_id,
                "progress": progress,
                "destination": stops[0]["station_id"] if stops else None,
                "eta": eta,
                "destination_eta": destination_eta,
            })
        return vehicles
