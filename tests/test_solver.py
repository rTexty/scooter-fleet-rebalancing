import copy
import heapq
import itertools
import math
import unittest

from backend.solver import plan


class TinyGraph:
    def __init__(self, rows):
        self.edges = {}
        self.adjacency = {}
        self.closed = set()
        for edge_id, source, target, distance, minutes in rows:
            row = {
                "id": edge_id,
                "from": source,
                "to": target,
                "distance_km": float(distance),
                "travel_minutes": {"daytime": float(minutes)},
            }
            self.edges[edge_id] = row
            self.adjacency.setdefault(source, []).append(edge_id)

    def close(self, edge_id):
        self.closed.add(edge_id)

    def path(self, start, end, period, weight="time"):
        if start == end:
            return {"edge_ids": [], "distance_km": 0.0, "minutes": 0.0, "expanded": [start]}
        key = (lambda edge: edge["distance_km"]) if weight == "distance" else (
            lambda edge: edge["travel_minutes"][period]
        )
        distances = {start: 0.0}
        previous = {}
        heap = [(0.0, start)]
        expanded = []
        while heap:
            cost, node = heapq.heappop(heap)
            if cost != distances.get(node):
                continue
            expanded.append(node)
            if node == end:
                break
            for edge_id in sorted(self.adjacency.get(node, [])):
                if edge_id in self.closed:
                    continue
                edge = self.edges[edge_id]
                candidate = cost + key(edge)
                target = edge["to"]
                if candidate < distances.get(target, math.inf):
                    distances[target] = candidate
                    previous[target] = (node, edge_id)
                    heapq.heappush(heap, (candidate, target))
        if end not in distances:
            return None
        edge_ids = []
        node = end
        while node != start:
            node, edge_id = previous[node]
            edge_ids.append(edge_id)
        edge_ids.reverse()
        distance = sum(self.edges[edge_id]["distance_km"] for edge_id in edge_ids)
        minutes = sum(self.edges[edge_id]["travel_minutes"][period] for edge_id in edge_ids)
        return {
            "edge_ids": edge_ids,
            "distance_km": distance,
            "minutes": minutes,
            "expanded": expanded,
        }


def station(station_id, node_id, available, target):
    return {
        "id": station_id,
        "node_id": node_id,
        "kind": "test",
        "available": available,
        "target": target,
    }


def make_case(edge_rows, stations, deadline=100.0, vehicle_ids=("van-1",)):
    node_ids = {row[1] for row in edge_rows} | {row[2] for row in edge_rows}
    node_ids.update(item["node_id"] for item in stations)
    edges = [
        {
            "id": edge_id,
            "from": source,
            "to": target,
            "distance_km": float(distance),
            "travel_minutes": {"daytime": float(minutes)},
        }
        for edge_id, source, target, distance, minutes in edge_rows
    ]
    return {
        "version": 2,
        "id": "solver-test",
        "difficulty": "test",
        "period": "daytime",
        "deadline_minutes": float(deadline),
        "seed": 0,
        "nodes": [{"id": node_id} for node_id in sorted(node_ids)],
        "edges": edges,
        "stations": stations,
        "trucks": [
            {"id": vehicle_id, "start_node_id": "O", "capacity": 10, "initial_load": 0}
            for vehicle_id in vehicle_ids
        ],
        "events": [],
    }


def inventory_of(case):
    return {item["id"]: item["available"] for item in case["stations"]}


def edge_lookup(case):
    return {edge["id"]: edge for edge in case["edges"]}


def station_nodes(case):
    return {item["id"]: item["node_id"] for item in case["stations"]}


def replay_routes(case, routes, vehicles):
    edges = edge_lookup(case)
    stations = station_nodes(case)
    total_distance = 0.0
    service_times = []
    end_loads = {}
    for route in routes:
        vehicle = vehicles[route["truck_id"]]
        node = vehicle["node"]
        load = vehicle["load"]
        minute = vehicle.get("ready", 0.0)
        for stop in route["stops"]:
            for edge_id in stop["edge_ids"]:
                edge = edges[edge_id]
                assert edge["from"] == node, (route["truck_id"], stop, edge_id, node)
                node = edge["to"]
                total_distance += edge["distance_km"]
                minute += edge["travel_minutes"]["daytime"]
            if not stop["edge_ids"]:
                assert node == stations[stop["station_id"]]
            assert node == stations[stop["station_id"]]
            load += stop["pickup"] - stop["drop"]
            assert 0 <= load <= 10
            service_times.append(minute)
        end_loads[route["truck_id"]] = load
    return total_distance, service_times, end_loads


def service_totals(routes):
    pickups = {}
    drops = {}
    for route in routes:
        for stop in route["stops"]:
            pickups[stop["station_id"]] = pickups.get(stop["station_id"], 0) + stop["pickup"]
            drops[stop["station_id"]] = drops.get(stop["station_id"], 0) + stop["drop"]
    return pickups, drops


def without_latency(result):
    value = copy.deepcopy(result)
    value["inspector"].pop("latency_ms", None)
    return value


class SolverRegressionTests(unittest.TestCase):
    def test_dispatch_balances_work_within_economy_distance_limit(self):
        vehicles = {"one": {"node": "S", "load": 0}, "two": {"node": "B", "load": 0}}
        for approach, expected_trucks, expected_km in [
            (4.15, 2, 24.15),  # Exactly 15% above the 21 km solo route.
            (4.16, 1, 21),
        ]:
            with self.subTest(approach=approach):
                rows = [("sd", "S", "D", 10, 10), ("ds", "D", "S", 1, 1),
                        ("bs", "B", "S", approach, 1)]
                case = make_case(rows, [station("s", "S", 20, 0), station("d", "D", 0, 20)],
                                 vehicle_ids=tuple(vehicles))
                graph = TinyGraph(rows)
                economy = plan(case, graph, inventory_of(case), vehicles)
                routes = plan(case, graph, inventory_of(case), vehicles, balance_workload=True)["routes"]
                km, times, loads = replay_routes(case, routes, vehicles)
                base_km, base_times, _ = replay_routes(case, economy["routes"], vehicles)
                self.assertAlmostEqual(base_km, 21)
                self.assertAlmostEqual(km, expected_km)
                self.assertEqual(sum(bool(r["stops"]) for r in routes), expected_trucks)
                self.assertEqual(max(times) < max(base_times), expected_trucks == 2)
                self.assertEqual(service_totals(routes), ({"s": 20, "d": 0}, {"s": 0, "d": 20}))
                self.assertTrue(all(load == 0 for load in loads.values()))

    def test_simple_split_pickup_drop_and_explicit_edges(self):
        rows = [("os", "O", "S", 1, 1), ("sd", "S", "D", 2, 2)]
        case = make_case(rows, [station("S", "S", 6, 2), station("D", "D", 0, 4)])
        vehicles = {"van-1": {"node": "O", "load": 0, "ready": 0.0}}

        result = plan(case, TinyGraph(rows), inventory_of(case), vehicles, algorithm="greedy")

        self.assertEqual(result["inspector"]["unassigned"], 0)
        stops = result["routes"][0]["stops"]
        self.assertEqual([(stop["station_id"], stop["pickup"], stop["drop"]) for stop in stops], [("S", 4, 0), ("D", 0, 4)])
        self.assertEqual(stops[0]["edge_ids"], ["os"])
        self.assertEqual(stops[1]["edge_ids"], ["sd"])
        replay_routes(case, result["routes"], vehicles)

    def test_capacity_ten_forces_multiple_trips(self):
        rows = [
            ("os", "O", "S", 1, 1),
            ("sd", "S", "D", 1, 1),
            ("ds", "D", "S", 1, 1),
        ]
        case = make_case(rows, [station("S", "S", 14, 0), station("D", "D", 0, 14)])
        vehicles = {"van-1": {"node": "O", "load": 0, "ready": 0.0}}

        result = plan(case, TinyGraph(rows), inventory_of(case), vehicles, algorithm="greedy")

        self.assertEqual(result["inspector"]["unassigned"], 0)
        stops = result["routes"][0]["stops"]
        self.assertEqual(
            [(stop["pickup"], stop["drop"]) for stop in stops],
            [(10, 0), (0, 10), (4, 0), (0, 4)],
        )
        replay_routes(case, result["routes"], vehicles)

    def test_full_in_flight_load_unloads_before_pickup(self):
        rows = [
            ("od", "O", "D", 1, 1),
            ("de", "D", "E", 1, 1),
            ("es", "E", "S", 1, 1),
            ("se", "S", "E", 1, 1),
        ]
        case = make_case(rows, [station("S", "S", 4, 0), station("D", "D", 0, 6), station("E", "E", 0, 8)])
        vehicles = {"van-1": {"node": "O", "load": 10, "ready": 3.0}}

        result = plan(case, TinyGraph(rows), inventory_of(case), vehicles, algorithm="greedy")

        self.assertEqual(result["inspector"]["unassigned"], 0)
        stops = result["routes"][0]["stops"]
        self.assertGreater(stops[0]["drop"], 0)
        self.assertEqual(stops[0]["pickup"], 0)
        first_pickup = next(index for index, stop in enumerate(stops) if stop["pickup"])
        self.assertGreater(first_pickup, 0)
        replay_routes(case, result["routes"], vehicles)

    def test_partial_initial_load_can_top_up_when_supply_is_on_delivery_path(self):
        rows = [
            ("os", "O", "S", 1, 1),
            ("sd", "S", "D", 1, 1),
            ("od", "O", "D", 5, 5),
            ("ds", "D", "S", 1, 1),
        ]
        case = make_case(rows, [station("S", "S", 4, 0), station("D", "D", 0, 10)])
        vehicles = {"van-1": {"node": "O", "load": 6, "ready": 0.0}}

        result = plan(case, TinyGraph(rows), inventory_of(case), vehicles, algorithm="greedy")

        stops = result["routes"][0]["stops"]
        self.assertEqual(
            [(stop["station_id"], stop["pickup"], stop["drop"]) for stop in stops],
            [("S", 4, 0), ("D", 0, 10)],
        )
        distance, _, end_loads = replay_routes(case, result["routes"], vehicles)
        self.assertAlmostEqual(distance, 2.0)
        self.assertEqual(end_loads["van-1"], 0)
        self.assertEqual(result["inspector"]["unassigned"], 0)

    def test_projected_anchor_uses_detour_after_closure(self):
        rows = [
            ("ab", "A", "B", 2, 4),
            ("bd", "B", "D", 1, 1),
            ("bc", "B", "C", 2, 2),
            ("cd", "C", "D", 2, 2),
        ]
        case = make_case(rows, [station("D", "D", 0, 6)])
        vehicles = {"van-1": {"node": "B", "load": 6, "ready": 7.5}}
        graph = TinyGraph(rows)
        graph.close("bd")

        result = plan(case, graph, inventory_of(case), vehicles, algorithm="greedy")

        self.assertEqual(result["inspector"]["unassigned"], 0)
        stops = result["routes"][0]["stops"]
        self.assertEqual(len(stops), 1)
        self.assertEqual(stops[0]["drop"], 6)
        self.assertEqual(stops[0]["edge_ids"], ["bc", "cd"])
        replay_routes(case, result["routes"], vehicles)

    def test_disconnected_demand_is_left_unassigned_without_invalid_stops(self):
        rows = [("os", "O", "S", 1, 1)]
        case = make_case(rows, [station("S", "S", 4, 0), station("X", "X", 0, 4)])
        vehicles = {"van-1": {"node": "O", "load": 0, "ready": 0.0}}

        result = plan(case, TinyGraph(rows), inventory_of(case), vehicles, algorithm="hill", budget=20)

        self.assertGreaterEqual(result["inspector"]["unassigned"], 4)
        self.assertEqual(result["routes"][0]["stops"], [])
        replay_routes(case, result["routes"], vehicles)

    def test_deadline_selects_time_path_and_loose_deadline_selects_distance_path(self):
        rows = [
            ("os", "O", "S", 1, 1),
            ("sd", "S", "D", 1, 12),
            ("sf", "S", "F", 3, 3),
            ("fd", "F", "D", 3, 3),
        ]
        stations = [station("S", "S", 4, 0), station("D", "D", 0, 4)]
        tight_case = make_case(rows, stations, deadline=8.0)
        loose_case = make_case(rows, copy.deepcopy(stations), deadline=100.0)
        vehicles = {"van-1": {"node": "O", "load": 0, "ready": 0.0}}

        tight = plan(tight_case, TinyGraph(rows), inventory_of(tight_case), vehicles, algorithm="greedy")
        loose = plan(loose_case, TinyGraph(rows), inventory_of(loose_case), vehicles, algorithm="greedy")

        tight_drop = tight["routes"][0]["stops"][-1]
        loose_drop = loose["routes"][0]["stops"][-1]
        self.assertEqual(tight_drop["edge_ids"], ["sf", "fd"])
        self.assertEqual(loose_drop["edge_ids"], ["sd"])

    def test_deadline_lookahead_prefers_fast_path_before_late_second_drop(self):
        rows = [
            ("os", "O", "S", 1, 1),
            ("sd", "S", "D1", 1, 4),
            ("sf", "S", "F", 2, 1),
            ("fd", "F", "D1", 2, 1),
            ("de", "D1", "D2", 1, 6),
        ]
        case = make_case(
            rows,
            [station("S", "S", 2, 0), station("D1", "D1", 0, 1), station("D2", "D2", 0, 1)],
            deadline=10.0,
        )
        vehicles = {"van-1": {"node": "O", "load": 0, "ready": 0.0}}

        result = plan(case, TinyGraph(rows), inventory_of(case), vehicles, algorithm="greedy")

        first_drop = next(stop for stop in result["routes"][0]["stops"] if stop["station_id"] == "D1")
        self.assertEqual(first_drop["edge_ids"], ["sf", "fd"])
        distance, service_times, _ = replay_routes(case, result["routes"], vehicles)
        self.assertLessEqual(max(service_times), 10.0)
        self.assertAlmostEqual(result["inspector"]["history"][-1]["distance_km"], distance)

    def test_fleet_uses_parallel_initial_loads_independently(self):
        rows = [
            ("oa", "O1", "DA", 1, 1),
            ("ob", "O2", "DB", 1, 1),
            ("ab", "DA", "DB", 20, 20),
        ]
        case = make_case(
            rows,
            [station("DA", "DA", 0, 5), station("DB", "DB", 0, 5)],
            deadline=2.0,
            vehicle_ids=("van-1", "van-2"),
        )
        vehicles = {
            "van-1": {"node": "O1", "load": 5, "ready": 0.0},
            "van-2": {"node": "O2", "load": 5, "ready": 0.0},
        }

        result = plan(case, TinyGraph(rows), inventory_of(case), vehicles, algorithm="greedy")

        self.assertEqual(result["inspector"]["unassigned"], 0)
        self.assertEqual(len(result["routes"]), 2)
        self.assertTrue(all(route["stops"] for route in result["routes"]))
        _, service_times, end_loads = replay_routes(case, result["routes"], vehicles)
        self.assertTrue(all(minute <= 2.0 for minute in service_times))
        self.assertEqual(end_loads, {"van-1": 0, "van-2": 0})

    def test_parallel_greedy_splits_work_across_empty_vehicles_for_tight_deadline(self):
        rows = [
            ("o1s1", "O1", "S1", 1, 1),
            ("s1d1", "S1", "D1", 1, 1),
            ("d1s1", "D1", "S1", 1, 1),
            ("o2s2", "O2", "S2", 1, 1),
            ("s2d2", "S2", "D2", 1, 1),
            ("d2s2", "D2", "S2", 1, 1),
            ("d1s2", "D1", "S2", 4, 4),
            ("d2s1", "D2", "S1", 4, 4),
        ]
        case = make_case(
            rows,
            [
                station("S1", "S1", 8, 0),
                station("D1", "D1", 0, 8),
                station("S2", "S2", 8, 0),
                station("D2", "D2", 0, 8),
            ],
            deadline=3.0,
            vehicle_ids=("van-1", "van-2"),
        )
        vehicles = {
            "van-1": {"node": "O1", "load": 0, "ready": 0.0},
            "van-2": {"node": "O2", "load": 0, "ready": 0.0},
        }

        result = plan(case, TinyGraph(rows), inventory_of(case), vehicles, algorithm="greedy")

        self.assertEqual(result["inspector"]["unassigned"], 0)
        self.assertTrue(all(route["stops"] for route in result["routes"]))
        _, service_times, _ = replay_routes(case, result["routes"], vehicles)
        self.assertTrue(service_times)
        self.assertLessEqual(max(service_times), 3.0)

    def test_split_pickup_shares_one_supply_without_over_reservation(self):
        rows = [
            ("os", "O", "S", 1, 1),
            ("sd", "S", "D", 1, 1),
            ("ds", "D", "S", 1, 1),
        ]
        case = make_case(
            rows,
            [station("S", "S", 14, 0), station("D", "D", 0, 14)],
            deadline=3.0,
            vehicle_ids=("van-1", "van-2"),
        )
        vehicles = {
            "van-1": {"node": "O", "load": 0, "ready": 0.0},
            "van-2": {"node": "O", "load": 0, "ready": 0.0},
        }

        result = plan(case, TinyGraph(rows), inventory_of(case), vehicles, algorithm="greedy")

        pickups, drops = service_totals(result["routes"])
        self.assertEqual(pickups.get("S", 0), 14)
        self.assertEqual(drops.get("D", 0), 14)
        self.assertLessEqual(max(stop["pickup"] for route in result["routes"] for stop in route["stops"]), 10)
        self.assertTrue(all(route["stops"] for route in result["routes"]))
        self.assertEqual(result["inspector"]["unassigned"], 0)
        replay_routes(case, result["routes"], vehicles)

    def test_stranded_full_vehicle_does_not_block_reachable_pickup_by_fleet(self):
        rows = [
            ("os", "O", "S", 1, 1),
            ("sd", "S", "D", 1, 1),
            ("ds", "D", "S", 1, 1),
        ]
        case = make_case(
            rows,
            [station("S", "S", 10, 0), station("D", "D", 0, 10)],
            vehicle_ids=("free", "trapped"),
        )
        vehicles = {
            "free": {"node": "O", "load": 0, "ready": 0.0},
            "trapped": {"node": "Z", "load": 10, "ready": 0.0},
        }

        result = plan(case, TinyGraph(rows), inventory_of(case), vehicles, algorithm="greedy")

        _, drops = service_totals(result["routes"])
        self.assertEqual(drops.get("D", 0), 10)
        self.assertEqual(result["inspector"]["unassigned"], 10)
        replay_routes(case, result["routes"], vehicles)

    def test_zero_duration_edges_and_empty_case_do_not_stall(self):
        rows = [("os", "O", "S", 0, 0), ("sd", "S", "D", 0, 0)]
        case = make_case(rows, [station("S", "S", 2, 0), station("D", "D", 0, 2)], deadline=0.0)
        vehicles = {"van-1": {"node": "O", "load": 0, "ready": 0.0}}
        result = plan(case, TinyGraph(rows), inventory_of(case), vehicles, algorithm="hill", budget=5)
        self.assertEqual(result["inspector"]["unassigned"], 0)
        replay_routes(case, result["routes"], vehicles)

        empty_case = make_case(rows, [station("S", "S", 0, 0), station("D", "D", 0, 0)], deadline=0.0)
        empty = plan(empty_case, TinyGraph(rows), inventory_of(empty_case), vehicles, algorithm="anneal", budget=5)
        self.assertEqual(empty["inspector"]["unassigned"], 0)
        self.assertEqual(empty["routes"][0]["stops"], [])

    def test_deterministic_output_and_bounded_real_inspector(self):
        rows = [
            ("os", "O", "S", 1, 1),
            ("sd", "S", "D", 1, 1),
            ("ds", "D", "S", 1, 1),
        ]
        case = make_case(rows, [station("S", "S", 14, 0), station("D", "D", 0, 14)])
        vehicles = {"van-1": {"node": "O", "load": 0, "ready": 0.0}}
        graph = TinyGraph(rows)

        for algorithm in ("greedy", "hill", "anneal"):
            first = plan(case, graph, inventory_of(case), vehicles, algorithm=algorithm, seed=7, budget=8)
            second = plan(case, graph, inventory_of(case), vehicles, algorithm=algorithm, seed=7, budget=8)
            self.assertEqual(without_latency(first), without_latency(second))
            inspector = first["inspector"]
            self.assertEqual(inspector["algorithm"], algorithm)
            self.assertGreaterEqual(inspector["latency_ms"], 0.0)
            self.assertIsInstance(inspector["expanded"], list)
            self.assertIsInstance(inspector["unassigned"], int)
            self.assertLessEqual(len(inspector["history"]), 9)
            for row in inspector["history"]:
                self.assertIn("iteration", row)
                self.assertIn("distance_km", row)
                self.assertIn("makespan_minutes", row)
                self.assertIn("accepted", row)

    def test_hill_matches_tiny_exact_enumeration(self):
        rows = [
            ("os", "O", "S", 1, 1),
            ("sa", "S", "A", 1, 1),
            ("sb", "S", "B", 4, 4),
            ("ab", "A", "B", 10, 10),
            ("ba", "B", "A", 1, 1),
        ]
        case = make_case(rows, [station("S", "S", 2, 0), station("A", "A", 0, 1), station("B", "B", 0, 1)])
        vehicles = {"van-1": {"node": "O", "load": 0, "ready": 0.0}}
        graph = TinyGraph(rows)

        def travel_distance(source, target):
            path = graph.path(source, target, "daytime", weight="distance")
            return math.inf if path is None else path["distance_km"]

        best = math.inf
        pickup_patterns = [[("P", 2)], [("P", 1), ("P", 1)]]
        for pattern in pickup_patterns:
            events = pattern + [("A", 1), ("B", 1)]
            for ordering in set(itertools.permutations(events)):
                node = "O"
                load = 0
                picked = 0
                delivered = set()
                distance = 0.0
                feasible = True
                for kind, quantity in ordering:
                    target = "S" if kind == "P" else kind
                    distance += travel_distance(node, target)
                    node = target
                    if kind == "P":
                        picked += quantity
                        load += quantity
                        if picked > 2 or load > 2:
                            feasible = False
                            break
                    else:
                        if load < quantity or kind in delivered:
                            feasible = False
                            break
                        load -= quantity
                        delivered.add(kind)
                if feasible and picked == 2 and delivered == {"A", "B"} and load == 0:
                    best = min(best, distance)

        result = plan(case, graph, inventory_of(case), vehicles, algorithm="hill", budget=60)
        distance, _, end_loads = replay_routes(case, result["routes"], vehicles)

        self.assertEqual(result["inspector"]["unassigned"], 0)
        self.assertEqual(end_loads["van-1"], 0)
        self.assertAlmostEqual(distance, best)
        self.assertAlmostEqual(best, 6.0)

    def test_hill_and_anneal_do_not_worsen_greedy_distance_bound(self):
        rows = [
            ("os", "O", "S", 1, 1),
            ("sd", "S", "D", 1, 1),
            ("ds", "D", "S", 1, 1),
        ]
        case = make_case(rows, [station("S", "S", 14, 0), station("D", "D", 0, 14)])
        vehicles = {"van-1": {"node": "O", "load": 0, "ready": 0.0}}
        graph = TinyGraph(rows)

        greedy = plan(case, graph, inventory_of(case), vehicles, algorithm="greedy")
        hill = plan(case, graph, inventory_of(case), vehicles, algorithm="hill", budget=40)
        anneal = plan(case, graph, inventory_of(case), vehicles, algorithm="anneal", seed=5, budget=40)
        greedy_distance, _, _ = replay_routes(case, greedy["routes"], vehicles)
        hill_distance, _, _ = replay_routes(case, hill["routes"], vehicles)
        anneal_distance, _, _ = replay_routes(case, anneal["routes"], vehicles)

        self.assertEqual(greedy["inspector"]["unassigned"], 0)
        self.assertEqual(hill["inspector"]["unassigned"], 0)
        self.assertEqual(anneal["inspector"]["unassigned"], 0)
        self.assertLessEqual(hill_distance, greedy_distance + 1e-9)
        self.assertLessEqual(anneal_distance, greedy_distance + 1e-9)


if __name__ == "__main__":
    unittest.main()
