"""Deterministic split-pickup allocator and local-search optimizer.

The module uses only the Python standard library. It consumes the frozen graph
contract through ``graph.path`` and never calls a simulator, validator, or
external solver.
"""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass
from typing import Dict, Iterable, Iterator, List, Mapping, Optional, Tuple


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


def _copy_mutable(solution: Mapping[str, Tuple[_Op, ...]]) -> Dict[str, List[_Op]]:
    return {str(vehicle_id): list(ops) for vehicle_id, ops in solution.items()}


def _freeze(solution: Mapping[str, List[_Op]]) -> Dict[str, Tuple[_Op, ...]]:
    return {str(vehicle_id): tuple(ops) for vehicle_id, ops in sorted(solution.items())}


def _solution_key(solution: Mapping[str, Tuple[_Op, ...]]) -> Tuple[Tuple[str, Tuple[_Op, ...]], ...]:
    return tuple((str(vehicle_id), tuple(ops)) for vehicle_id, ops in sorted(solution.items()))


def _sign(value: int) -> int:
    return 1 if value > 0 else -1


def _coalesce(ops: Iterable[_Op]) -> List[_Op]:
    merged: List[_Op] = []
    for op in ops:
        if op.qty == 0:
            continue
        if merged and merged[-1].station_id == op.station_id and _sign(merged[-1].qty) == _sign(op.qty):
            merged[-1] = _Op(op.station_id, merged[-1].qty + op.qty)
        else:
            merged.append(op)
    return merged


def _objective(unassigned: int, lateness: float, distance: float, makespan: float):
    return (int(unassigned), round(lateness, 9), round(distance, 9), round(makespan, 9))


def _evaluate(ctx: _Context, solution: Mapping[str, Tuple[_Op, ...]], prefer_time_paths: bool = False) -> _Evaluation:
    remaining_supply = dict(ctx.supply)
    remaining_demand = dict(ctx.demand)
    routes: List[dict] = []
    effective: Dict[str, Tuple[_Op, ...]] = {}
    end_loads: Dict[str, int] = {}
    total_distance = 0.0
    total_lateness = 0.0
    finish_times: List[float] = []

    for vehicle_id in ctx.vehicle_ids:
        vehicle = ctx.vehicles[vehicle_id]
        node = vehicle["node"]
        minute = vehicle["ready"]
        load = vehicle["load"]
        capacity = vehicle["capacity"]
        stops: List[dict] = []
        effective_ops: List[_Op] = []

        for op in _coalesce(solution.get(vehicle_id, ())):
            if op.qty > 0:
                if op.station_id not in ctx.supply:
                    continue
                qty = min(op.qty, remaining_supply.get(op.station_id, 0), max(0, capacity - load))
            else:
                if op.station_id not in ctx.demand:
                    continue
                qty = min(-op.qty, remaining_demand.get(op.station_id, 0), load)
            if qty <= 0 or op.station_id not in ctx.station_node:
                continue
            target_node = ctx.station_node[op.station_id]
            leg = ctx.choose_leg(node, target_node, minute, prefer_time=prefer_time_paths)
            if leg is None:
                continue

            minute += leg.minutes
            node = target_node
            if op.qty > 0:
                load += qty
                remaining_supply[op.station_id] -= qty
                pickup, drop = qty, 0
                signed_qty = qty
            else:
                load -= qty
                remaining_demand[op.station_id] -= qty
                pickup, drop = 0, qty
                signed_qty = -qty

            total_distance += leg.distance_km
            total_lateness += max(0.0, minute - ctx.deadline)
            stops.append(
                {
                    "station_id": op.station_id,
                    "pickup": pickup,
                    "drop": drop,
                    "edge_ids": list(leg.edge_ids),
                }
            )
            effective_ops.append(_Op(op.station_id, signed_qty))

        routes.append({"truck_id": vehicle_id, "stops": stops})
        effective[vehicle_id] = tuple(_coalesce(effective_ops))
        end_loads[vehicle_id] = load
        finish_times.append(minute)

    unassigned = int(sum(remaining_supply.values()) + sum(remaining_demand.values()) + sum(end_loads.values()))
    makespan = max(finish_times) if finish_times else 0.0
    return _Evaluation(
        solution=effective,
        routes=routes,
        unassigned=unassigned,
        lateness=total_lateness,
        distance=total_distance,
        makespan=makespan,
        objective=_objective(unassigned, total_lateness, total_distance, makespan),
    )


def _better(candidate: _Evaluation, incumbent: _Evaluation) -> bool:
    return candidate.objective < incumbent.objective


def _greedy_solution(
    ctx: _Context,
    serial_order: Optional[List[str]] = None,
    prefer_time: bool = False,
    top_up: bool = False,
) -> Dict[str, Tuple[_Op, ...]]:
    remaining_supply = dict(ctx.supply)
    remaining_demand = dict(ctx.demand)
    states = {
        vehicle_id: {
            "node": ctx.vehicles[vehicle_id]["node"],
            "time": ctx.vehicles[vehicle_id]["ready"],
            "load": ctx.vehicles[vehicle_id]["load"],
            "route": [],
        }
        for vehicle_id in ctx.vehicle_ids
    }

    def useful_load() -> int:
        total = 0
        for vehicle_id, state in states.items():
            if state["load"] <= 0:
                continue
            for demand_id, amount in sorted(remaining_demand.items()):
                if amount > 0 and ctx.reachable(state["node"], ctx.station_node[demand_id]):
                    total += state["load"]
                    break
        return int(total)

    def needed_pickups() -> int:
        return max(0, int(sum(remaining_demand.values())) - useful_load())

    def demand_reachable_from(station_id: str) -> bool:
        source_node = ctx.station_node[station_id]
        for demand_id, amount in sorted(remaining_demand.items()):
            if amount > 0 and ctx.reachable(source_node, ctx.station_node[demand_id]):
                return True
        return False

    def apply_leg(state: dict, station_id: str, leg: _Leg, qty: int) -> None:
        state["time"] += leg.minutes
        state["node"] = ctx.station_node[station_id]
        state["load"] += qty
        state["route"].append(_Op(station_id, qty))

    def delivery_run(vehicle_id: str) -> bool:
        state = states[vehicle_id]
        changed = False
        while state["load"] > 0:
            best = None
            for station_id, amount in sorted(remaining_demand.items()):
                if amount <= 0:
                    continue
                target_node = ctx.station_node[station_id]
                leg = ctx.choose_leg(state["node"], target_node, state["time"], prefer_time=prefer_time)
                if leg is None:
                    continue
                lateness = max(0.0, state["time"] + leg.minutes - ctx.deadline)
                key = (round(lateness, 9), round(leg.distance_km, 9), round(leg.minutes, 9), station_id)
                if best is None or key < best[0]:
                    best = (key, station_id, leg)
            if best is None:
                break
            _, station_id, leg = best
            qty = min(state["load"], remaining_demand[station_id])
            if qty <= 0:
                break
            apply_leg(state, station_id, leg, -qty)
            remaining_demand[station_id] -= qty
            changed = True
        return changed

    def pickup_run(vehicle_id: str, limit: Optional[int] = None) -> bool:
        state = states[vehicle_id]
        capacity = ctx.vehicles[vehicle_id]["capacity"]
        changed = False
        picked_this_run = 0
        while state["load"] < capacity and needed_pickups() > 0:
            if limit is not None and picked_this_run >= limit:
                break
            best = None
            for station_id, amount in sorted(remaining_supply.items()):
                if amount <= 0 or not demand_reachable_from(station_id):
                    continue
                target_node = ctx.station_node[station_id]
                leg = ctx.choose_leg(state["node"], target_node, state["time"], prefer_time=prefer_time)
                if leg is None:
                    continue
                lateness = max(0.0, state["time"] + leg.minutes - ctx.deadline)
                key = (round(lateness, 9), round(leg.distance_km, 9), round(leg.minutes, 9), station_id)
                if best is None or key < best[0]:
                    best = (key, station_id, leg)
            if best is None:
                break
            _, station_id, leg = best
            qty = min(capacity - state["load"], remaining_supply[station_id], needed_pickups())
            if limit is not None:
                qty = min(qty, limit - picked_this_run)
            if qty <= 0:
                break
            apply_leg(state, station_id, leg, qty)
            remaining_supply[station_id] -= qty
            picked_this_run += qty
            changed = True
        return changed

    def work_once(vehicle_id: str, share_work: bool = False, fair_pickup_limit: Optional[int] = None) -> bool:
        state = states[vehicle_id]
        capacity = ctx.vehicles[vehicle_id]["capacity"]
        changed = False
        picked_this_cycle = False

        def pickup_limit():
            return fair_pickup_limit if share_work else None

        if top_up and state["load"] < capacity and needed_pickups() > 0:
            picked_this_cycle = pickup_run(vehicle_id, limit=pickup_limit())
            changed = changed or picked_this_cycle
        if state["load"] > 0:
            changed = delivery_run(vehicle_id) or changed
        spare = capacity - state["load"]
        if not picked_this_cycle and spare > 0 and needed_pickups() > 0:
            picked = pickup_run(vehicle_id, limit=pickup_limit())
            if picked:
                changed = True
                delivery_run(vehicle_id)
        return changed

    if serial_order is None:
        blocked = set()
        initial_needed = needed_pickups()
        vehicle_count = max(1, len(ctx.vehicle_ids))
        while len(blocked) < len(ctx.vehicle_ids):
            candidates = [vehicle_id for vehicle_id in ctx.vehicle_ids if vehicle_id not in blocked]
            if not candidates:
                break
            vehicle_id = min(candidates, key=lambda item: (states[item]["time"], item))
            capacity = ctx.vehicles[vehicle_id]["capacity"]
            fair_limit = max(1, min(capacity, int(math.ceil(initial_needed / vehicle_count)))) if initial_needed else None
            if not work_once(vehicle_id, share_work=True, fair_pickup_limit=fair_limit):
                blocked.add(vehicle_id)
    else:
        for vehicle_id in serial_order:
            while work_once(vehicle_id):
                pass

    return _freeze({vehicle_id: states[vehicle_id]["route"] for vehicle_id in ctx.vehicle_ids})


def _initial_best(ctx: _Context) -> _Evaluation:
    candidates: List[Dict[str, Tuple[_Op, ...]]] = []
    seen = set()

    def add_candidate(solution: Dict[str, Tuple[_Op, ...]]) -> None:
        key = _solution_key(solution)
        if key not in seen:
            seen.add(key)
            candidates.append(solution)

    partial_loads = any(
        0 < ctx.vehicles[vehicle_id]["load"] < ctx.vehicles[vehicle_id]["capacity"]
        for vehicle_id in ctx.vehicle_ids
    )
    top_up_modes = (False, True) if partial_loads else (False,)
    for top_up in top_up_modes:
        add_candidate(_greedy_solution(ctx, serial_order=None, top_up=top_up))
        if math.isfinite(ctx.deadline):
            add_candidate(_greedy_solution(ctx, serial_order=None, prefer_time=True, top_up=top_up))
    base_order = sorted(ctx.vehicle_ids, key=lambda item: (ctx.vehicles[item]["ready"], item))
    for first in base_order:
        order = [first] + [vehicle_id for vehicle_id in base_order if vehicle_id != first]
        for top_up in top_up_modes:
            add_candidate(_greedy_solution(ctx, serial_order=order, top_up=top_up))
            if math.isfinite(ctx.deadline):
                add_candidate(_greedy_solution(ctx, serial_order=order, prefer_time=True, top_up=top_up))

    best: Optional[_Evaluation] = None
    for solution in candidates:
        evaluation = _evaluate(ctx, solution)
        if best is None or _better(evaluation, best):
            best = evaluation
    if best is None:
        best = _evaluate(ctx, {vehicle_id: () for vehicle_id in ctx.vehicle_ids})
    return best


def _positions(solution: Mapping[str, Tuple[_Op, ...]]) -> List[Tuple[str, int, _Op]]:
    return [
        (vehicle_id, index, op)
        for vehicle_id in sorted(solution)
        for index, op in enumerate(solution[vehicle_id])
    ]


def _boundary_indices(ctx: _Context, vehicle_id: str, ops: Tuple[_Op, ...]) -> List[int]:
    boundaries = {0, len(ops)}
    load = ctx.vehicles[vehicle_id]["load"]
    for index, op in enumerate(ops):
        if load == 0:
            boundaries.add(index)
        load += op.qty
        if load == 0:
            boundaries.add(index + 1)
    return sorted(boundary for boundary in boundaries if 0 <= boundary <= len(ops))


def _deterministic_neighbors(ctx: _Context, solution: Mapping[str, Tuple[_Op, ...]]) -> Iterator[Dict[str, Tuple[_Op, ...]]]:
    base_key = _solution_key(solution)
    seen = {base_key}

    def make(mut: Dict[str, List[_Op]]):
        frozen = _freeze(mut)
        key = _solution_key(frozen)
        if key in seen:
            return None
        seen.add(key)
        return frozen

    positions = _positions(solution)
    vehicle_pairs = []
    for left_index in range(len(ctx.vehicle_ids)):
        for right_index in range(left_index + 1, len(ctx.vehicle_ids)):
            vehicle_pairs.append((ctx.vehicle_ids[left_index], ctx.vehicle_ids[right_index]))

    for left_vehicle, right_vehicle in vehicle_pairs:
        left_ops = solution.get(left_vehicle, ())
        right_ops = solution.get(right_vehicle, ())
        for left_cut in _boundary_indices(ctx, left_vehicle, left_ops):
            for right_cut in _boundary_indices(ctx, right_vehicle, right_ops):
                mut = _copy_mutable(solution)
                left_tail = list(left_ops[left_cut:])
                right_tail = list(right_ops[right_cut:])
                mut[left_vehicle] = list(left_ops[:left_cut]) + right_tail
                mut[right_vehicle] = list(right_ops[:right_cut]) + left_tail
                candidate = make(mut)
                if candidate is not None:
                    yield candidate

    nearby_positions = []
    for vehicle_id in ctx.vehicle_ids:
        for index, op in enumerate(solution.get(vehicle_id, ())):
            nearby_positions.append((vehicle_id, index, op))
    for left_index in range(len(nearby_positions)):
        left_vehicle, left_pos, left_op = nearby_positions[left_index]
        for right_index in range(left_index + 1, len(nearby_positions)):
            right_vehicle, right_pos, right_op = nearby_positions[right_index]
            if left_vehicle != right_vehicle or right_pos - left_pos > 3:
                continue
            if _sign(left_op.qty) != _sign(right_op.qty):
                continue
            mut = _copy_mutable(solution)
            mut[left_vehicle][left_pos], mut[right_vehicle][right_pos] = (
                mut[right_vehicle][right_pos],
                mut[left_vehicle][left_pos],
            )
            candidate = make(mut)
            if candidate is not None:
                yield candidate

    for vehicle_id in ctx.vehicle_ids:
        ops = solution.get(vehicle_id, ())
        for start in range(len(ops)):
            for end in range(start + 2, min(len(ops), start + 4) + 1):
                mut = _copy_mutable(solution)
                mut[vehicle_id][start:end] = reversed(mut[vehicle_id][start:end])
                candidate = make(mut)
                if candidate is not None:
                    yield candidate

    for left_index in range(len(positions)):
        for right_index in range(left_index + 1, len(positions)):
            left_vehicle, left_pos, left_op = positions[left_index]
            right_vehicle, right_pos, right_op = positions[right_index]
            if _sign(left_op.qty) != _sign(right_op.qty):
                continue
            mut = _copy_mutable(solution)
            mut[left_vehicle][left_pos], mut[right_vehicle][right_pos] = (
                mut[right_vehicle][right_pos],
                mut[left_vehicle][left_pos],
            )
            candidate = make(mut)
            if candidate is not None:
                yield candidate

    for left_vehicle, right_vehicle in vehicle_pairs:
        left_ops = solution.get(left_vehicle, ())
        right_ops = solution.get(right_vehicle, ())
        for left_cut in range(len(left_ops) + 1):
            for right_cut in range(len(right_ops) + 1):
                mut = _copy_mutable(solution)
                left_tail = list(left_ops[left_cut:])
                right_tail = list(right_ops[right_cut:])
                mut[left_vehicle] = list(left_ops[:left_cut]) + right_tail
                mut[right_vehicle] = list(right_ops[:right_cut]) + left_tail
                candidate = make(mut)
                if candidate is not None:
                    yield candidate

    for segment_length in (2, 3, 1):
        for source_vehicle in ctx.vehicle_ids:
            source_ops = solution.get(source_vehicle, ())
            for start in range(len(source_ops)):
                if start + segment_length > len(source_ops):
                    continue
                segment = list(source_ops[start:start + segment_length])
                for target_vehicle in ctx.vehicle_ids:
                    target_length = len(solution.get(target_vehicle, ()))
                    for target_pos in range(target_length + 1):
                        mut = _copy_mutable(solution)
                        del mut[source_vehicle][start:start + segment_length]
                        insert_pos = target_pos
                        if source_vehicle == target_vehicle:
                            if target_pos >= start and target_pos <= start + segment_length:
                                continue
                            if target_pos > start + segment_length:
                                insert_pos -= segment_length
                        mut[target_vehicle][insert_pos:insert_pos] = segment
                        candidate = make(mut)
                        if candidate is not None:
                            yield candidate

    for left_index in range(len(positions)):
        for right_index in range(left_index + 1, len(positions)):
            left_vehicle, left_pos, left_op = positions[left_index]
            right_vehicle, right_pos, right_op = positions[right_index]
            if _sign(left_op.qty) == _sign(right_op.qty):
                continue
            mut = _copy_mutable(solution)
            mut[left_vehicle][left_pos], mut[right_vehicle][right_pos] = (
                mut[right_vehicle][right_pos],
                mut[left_vehicle][left_pos],
            )
            candidate = make(mut)
            if candidate is not None:
                yield candidate

    for vehicle_id, index, op in positions:
        mut = _copy_mutable(solution)
        mut[vehicle_id].pop(index)
        candidate = make(mut)
        if candidate is not None:
            yield candidate

        if abs(op.qty) > 1:
            moved_qty = 1 if abs(op.qty) == 2 else abs(op.qty) // 2
            remaining_qty = abs(op.qty) - moved_qty
            for target_vehicle in ctx.vehicle_ids:
                mut = _copy_mutable(solution)
                mut[vehicle_id][index] = _Op(op.station_id, _sign(op.qty) * remaining_qty)
                insert_at = len(mut[target_vehicle])
                mut[target_vehicle].insert(insert_at, _Op(op.station_id, _sign(op.qty) * moved_qty))
                candidate = make(mut)
                if candidate is not None:
                    yield candidate

    represented_pickup: Dict[str, int] = {}
    represented_drop: Dict[str, int] = {}
    for _, _, op in positions:
        if op.qty > 0:
            represented_pickup[op.station_id] = represented_pickup.get(op.station_id, 0) + op.qty
        else:
            represented_drop[op.station_id] = represented_drop.get(op.station_id, 0) - op.qty

    for station_id, required in sorted(ctx.supply.items()):
        missing = required - represented_pickup.get(station_id, 0)
        if missing <= 0:
            continue
        for vehicle_id in ctx.vehicle_ids:
            mut = _copy_mutable(solution)
            qty = min(missing, ctx.vehicles[vehicle_id]["capacity"])
            mut[vehicle_id].append(_Op(station_id, qty))
            candidate = make(mut)
            if candidate is not None:
                yield candidate
    for station_id, required in sorted(ctx.demand.items()):
        missing = required - represented_drop.get(station_id, 0)
        if missing <= 0:
            continue
        for vehicle_id in ctx.vehicle_ids:
            mut = _copy_mutable(solution)
            qty = min(missing, ctx.vehicles[vehicle_id]["capacity"])
            mut[vehicle_id].append(_Op(station_id, -qty))
            candidate = make(mut)
            if candidate is not None:
                yield candidate

def _random_neighbor(ctx: _Context, solution: Mapping[str, Tuple[_Op, ...]], rng: random.Random) -> Dict[str, Tuple[_Op, ...]]:
    positions = _positions(solution)

    def swap_ops() -> Dict[str, Tuple[_Op, ...]]:
        mut = _copy_mutable(solution)
        if len(positions) < 2:
            return _freeze(mut)
        pairs = []
        same_sign_pairs = []
        for left_index in range(len(positions)):
            for right_index in range(left_index + 1, len(positions)):
                pair = (left_index, right_index)
                pairs.append(pair)
                if _sign(positions[left_index][2].qty) == _sign(positions[right_index][2].qty):
                    same_sign_pairs.append(pair)
        pool = same_sign_pairs if same_sign_pairs and rng.random() < 0.75 else pairs
        left, right = rng.choice(pool)
        left_vehicle, left_pos, _ = positions[left]
        right_vehicle, right_pos, _ = positions[right]
        mut[left_vehicle][left_pos], mut[right_vehicle][right_pos] = (
            mut[right_vehicle][right_pos],
            mut[left_vehicle][left_pos],
        )
        return _freeze(mut)

    def suffix_swap() -> Dict[str, Tuple[_Op, ...]]:
        mut = _copy_mutable(solution)
        if len(ctx.vehicle_ids) < 2:
            return swap_ops()
        left_vehicle, right_vehicle = rng.sample(ctx.vehicle_ids, 2)
        left_cut = rng.randrange(len(solution.get(left_vehicle, ())) + 1)
        right_cut = rng.randrange(len(solution.get(right_vehicle, ())) + 1)
        left_tail = list(solution.get(left_vehicle, ())[left_cut:])
        right_tail = list(solution.get(right_vehicle, ())[right_cut:])
        mut[left_vehicle] = list(solution.get(left_vehicle, ())[:left_cut]) + right_tail
        mut[right_vehicle] = list(solution.get(right_vehicle, ())[:right_cut]) + left_tail
        return _freeze(mut)

    def reverse_segment() -> Dict[str, Tuple[_Op, ...]]:
        nonempty = [vehicle_id for vehicle_id in ctx.vehicle_ids if len(solution.get(vehicle_id, ())) >= 2]
        if not nonempty:
            return swap_ops()
        vehicle_id = rng.choice(nonempty)
        length = len(solution[vehicle_id])
        start = rng.randrange(length - 1)
        end = rng.randrange(start + 2, length + 1)
        mut = _copy_mutable(solution)
        mut[vehicle_id][start:end] = reversed(mut[vehicle_id][start:end])
        return _freeze(mut)

    def move_segment() -> Dict[str, Tuple[_Op, ...]]:
        nonempty = [vehicle_id for vehicle_id in ctx.vehicle_ids if solution.get(vehicle_id, ())]
        if not nonempty:
            return _freeze(_copy_mutable(solution))
        source_vehicle = rng.choice(nonempty)
        source_ops = solution[source_vehicle]
        start = rng.randrange(len(source_ops))
        length = rng.randrange(1, min(3, len(source_ops) - start) + 1)
        mut = _copy_mutable(solution)
        segment = mut[source_vehicle][start:start + length]
        del mut[source_vehicle][start:start + length]
        target_vehicle = rng.choice(ctx.vehicle_ids)
        target_pos = rng.randrange(len(mut[target_vehicle]) + 1)
        mut[target_vehicle][target_pos:target_pos] = segment
        return _freeze(mut)

    def split_and_move() -> Dict[str, Tuple[_Op, ...]]:
        splittable = [position for position in positions if abs(position[2].qty) > 1]
        if not splittable:
            return move_segment()
        vehicle_id, index, op = rng.choice(splittable)
        moved_qty = rng.randrange(1, abs(op.qty))
        remaining_qty = abs(op.qty) - moved_qty
        mut = _copy_mutable(solution)
        if remaining_qty:
            mut[vehicle_id][index] = _Op(op.station_id, _sign(op.qty) * remaining_qty)
        else:
            mut[vehicle_id].pop(index)
        target_vehicle = rng.choice(ctx.vehicle_ids)
        target_pos = rng.randrange(len(mut[target_vehicle]) + 1)
        mut[target_vehicle].insert(target_pos, _Op(op.station_id, _sign(op.qty) * moved_qty))
        return _freeze(mut)

    def reallocate_quantity() -> Dict[str, Tuple[_Op, ...]]:
        mutable_ops = [position for position in positions if abs(position[2].qty) > 1]
        if not mutable_ops:
            return split_and_move()
        vehicle_id, index, op = rng.choice(mutable_ops)
        represented: Dict[str, int] = {}
        requirements = ctx.supply if op.qty > 0 else ctx.demand
        for _, _, other in positions:
            if (other.qty > 0) != (op.qty > 0):
                continue
            represented[other.station_id] = represented.get(other.station_id, 0) + abs(other.qty)
        alternatives = [
            station_id
            for station_id in sorted(requirements)
            if station_id != op.station_id and represented.get(station_id, 0) < requirements[station_id]
        ]
        if not alternatives:
            return split_and_move()
        target_station = rng.choice(alternatives)
        qty = 1
        mut = _copy_mutable(solution)
        mut[vehicle_id][index] = _Op(op.station_id, op.qty - _sign(op.qty) * qty)
        mut[vehicle_id].append(_Op(target_station, _sign(op.qty) * qty))
        return _freeze(mut)

    def add_or_remove() -> Dict[str, Tuple[_Op, ...]]:
        if positions and rng.random() < 0.5:
            vehicle_id, index, _ = rng.choice(positions)
            mut = _copy_mutable(solution)
            mut[vehicle_id].pop(index)
            return _freeze(mut)
        represented_pickup: Dict[str, int] = {}
        represented_drop: Dict[str, int] = {}
        for _, _, op in positions:
            if op.qty > 0:
                represented_pickup[op.station_id] = represented_pickup.get(op.station_id, 0) + op.qty
            else:
                represented_drop[op.station_id] = represented_drop.get(op.station_id, 0) - op.qty
        additions = []
        for station_id, required in sorted(ctx.supply.items()):
            missing = required - represented_pickup.get(station_id, 0)
            if missing > 0:
                additions.append((station_id, missing))
        for station_id, required in sorted(ctx.demand.items()):
            missing = required - represented_drop.get(station_id, 0)
            if missing > 0:
                additions.append((station_id, -missing))
        if not additions or not ctx.vehicle_ids:
            return move_segment()
        station_id, signed_missing = rng.choice(additions)
        vehicle_id = rng.choice(ctx.vehicle_ids)
        qty = rng.randrange(1, min(abs(signed_missing), ctx.vehicles[vehicle_id]["capacity"]) + 1)
        mut = _copy_mutable(solution)
        mut[vehicle_id].insert(
            rng.randrange(len(mut[vehicle_id]) + 1),
            _Op(station_id, _sign(signed_missing) * qty),
        )
        return _freeze(mut)

    roll = rng.random()
    if not positions:
        return add_or_remove()
    if roll < 0.22:
        return swap_ops()
    if roll < 0.42:
        return suffix_swap()
    if roll < 0.57:
        return reverse_segment()
    if roll < 0.72:
        return move_segment()
    if roll < 0.84:
        return split_and_move()
    if roll < 0.93:
        return reallocate_quantity()
    return add_or_remove()


def _history_row(iteration: int, evaluation: _Evaluation, accepted: bool) -> dict:
    return {
        "iteration": int(iteration),
        "distance_km": round(evaluation.distance, 6),
        "makespan_minutes": round(evaluation.makespan, 6),
        "accepted": bool(accepted),
    }


def _hill_climb(ctx: _Context, initial: _Evaluation, budget: int):
    current = initial
    history = [_history_row(0, current, True)]
    evaluations = 0
    while evaluations < budget:
        improved = False
        for candidate in _deterministic_neighbors(ctx, current.solution):
            if evaluations >= budget:
                break
            evaluation = _evaluate(ctx, candidate)
            evaluations += 1
            accepted = _better(evaluation, current)
            if accepted:
                current = evaluation
                improved = True
            history.append(_history_row(evaluations, evaluation, accepted))
            if accepted:
                break
        if not improved:
            break
    return current, history


def _scalar(evaluation: _Evaluation) -> float:
    return (
        evaluation.unassigned * 10000.0
        + evaluation.lateness * 100.0
        + evaluation.distance * 10.0
        + evaluation.makespan
    )


def _anneal(ctx: _Context, initial: _Evaluation, budget: int, seed: int):
    rng = random.Random(seed)
    current = initial
    best = initial
    history = [_history_row(0, current, True)]
    if budget <= 0:
        return best, history
    initial_temperature = max(1.0, _scalar(initial) / 20.0)
    for iteration in range(1, budget + 1):
        candidate = _random_neighbor(ctx, current.solution, rng)
        evaluation = _evaluate(ctx, candidate)
        accepted = _better(evaluation, current)
        if not accepted:
            fraction = (iteration - 1) / max(1, budget - 1)
            temperature = max(0.001, initial_temperature * (1.0 - fraction))
            delta = _scalar(evaluation) - _scalar(current)
            if delta < 0.0 or rng.random() < math.exp(-max(0.0, delta) / temperature):
                accepted = True
        if accepted:
            current = evaluation
        if _better(evaluation, best):
            best = evaluation
        history.append(_history_row(iteration, evaluation, accepted))
    return best, history


def plan(case, graph, inventory, vehicles, algorithm="hill", seed=0, budget=60):
    if algorithm not in {"greedy", "hill", "anneal"}:
        raise ValueError(f"unknown algorithm: {algorithm}")
    started = time.perf_counter()
    ctx = _Context(case, graph, inventory, vehicles)
    neighbor_budget = max(0, int(budget))
    initial = _initial_best(ctx)

    if algorithm == "greedy":
        best = initial
        history = [_history_row(0, initial, True)]
    elif algorithm == "hill":
        best, history = _hill_climb(ctx, initial, neighbor_budget)
    else:
        best, history = _anneal(ctx, initial, neighbor_budget, int(seed))

    if math.isfinite(ctx.deadline):
        time_oriented = _evaluate(ctx, best.solution, prefer_time_paths=True)
        if _better(time_oriented, best):
            best = time_oriented
            history.append(_history_row(len(history), best, True))

    latency_ms = (time.perf_counter() - started) * 1000.0
    return {
        "routes": best.routes,
        "inspector": {
            "algorithm": algorithm,
            "latency_ms": round(latency_ms, 3),
            "history": history,
            "expanded": list(ctx.expanded),
            "unassigned": int(best.unassigned),
        },
    }
