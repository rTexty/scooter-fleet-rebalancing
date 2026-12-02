import json
import math
import random
import time
import unittest
import zipfile
from pathlib import Path

from backend.graph import Graph, validate_scenario


EXTERNAL_ZIP = Path.home() / "Downloads" / "AyuGram Desktop" / "benchmarks_v2.zip"


def make_edge(edge_id, source, target, distance=1.0, morning=1.0, daytime=None, evening=None, night=None):
    daytime = morning if daytime is None else daytime
    evening = morning if evening is None else evening
    night = morning if night is None else night
    return {
        "id": edge_id,
        "from": source,
        "to": target,
        "distance_km": distance,
        "travel_minutes": {
            "morning": morning,
            "daytime": daytime,
            "evening": evening,
            "night": night,
        },
    }


def valid_case():
    return {
        "version": 2,
        "id": "graph_unit_valid",
        "difficulty": "test",
        "period": "morning",
        "deadline_minutes": 60,
        "seed": 7,
        "nodes": [
            {"id": "A", "x_km": 0.0, "y_km": 0.0},
            {"id": "B", "x_km": 1.0, "y_km": 0.0},
            {"id": "C", "x_km": 1.0, "y_km": 1.0},
            {"id": "D", "x_km": 2.0, "y_km": 0.0},
        ],
        "edges": [
            make_edge("ab", "A", "B"),
            make_edge("ba", "B", "A"),
            make_edge("bc", "B", "C"),
            make_edge("cb", "C", "B"),
            make_edge("bd", "B", "D"),
            make_edge("db", "D", "B"),
            make_edge("cd", "C", "D"),
            make_edge("dc", "D", "C"),
        ],
        "stations": [
            {"id": "sa", "node_id": "A", "kind": "residential", "available": 6, "target": 0},
            {"id": "sd", "node_id": "D", "kind": "transit", "available": 4, "target": 10},
        ],
        "trucks": [
            {"id": "v0", "start_node_id": "A", "capacity": 10, "initial_load": 0},
        ],
        "events": [],
    }


def routing_case():
    case = valid_case()
    case["edges"] = [
        make_edge("ab", "A", "B", distance=1.0, morning=2.0),
        make_edge("bd_fast", "B", "D", distance=5.0, morning=3.0, evening=20.0),
        make_edge("bc", "B", "C", distance=1.0, morning=3.0),
        make_edge("cd", "C", "D", distance=1.0, morning=3.0),
        make_edge("ad_avoid", "A", "D", distance=10.0, morning=30.0),
    ]
    return case


def scenario_for_network(nodes, edges):
    return {
        "version": 2,
        "id": "network_fixture",
        "difficulty": "test",
        "period": "morning",
        "deadline_minutes": 120,
        "seed": 11,
        "nodes": nodes,
        "edges": edges,
        "stations": [
            {
                "id": "station_start",
                "node_id": nodes[0]["id"],
                "kind": "residential",
                "available": 10,
                "target": 0,
            },
            {
                "id": "station_end",
                "node_id": nodes[-1]["id"],
                "kind": "transit",
                "available": 0,
                "target": 10,
            },
        ],
        "trucks": [
            {"id": "v0", "start_node_id": nodes[0]["id"], "capacity": 10, "initial_load": 0},
        ],
        "events": [],
    }


def cost_of(edge, period, weight):
    if weight == "distance":
        return edge["distance_km"]
    return edge["travel_minutes"][period]


def brute_force_simple_path(case, start, end, period, weight, closed=frozenset(), factors=None):
    factors = factors or {}
    adjacency = {}
    for edge in case["edges"]:
        adjacency.setdefault(edge["from"], []).append(edge)
    for outgoing in adjacency.values():
        outgoing.sort(key=lambda item: item["id"])

    best = None

    def visit(node, seen, edge_ids, cost):
        nonlocal best
        if node == end:
            candidate = (cost, tuple(edge_ids))
            if best is None or candidate < best:
                best = candidate
            return
        for edge in adjacency.get(node, []):
            if edge["id"] in closed:
                continue
            target = edge["to"]
            if target in seen:
                continue
            edge_cost = cost_of(edge, period, weight)
            if weight == "time":
                edge_cost *= factors.get(edge["id"], 1.0)
            visit(target, seen | {target}, edge_ids + [edge["id"]], cost + edge_cost)

    if start == end:
        return (0.0, ())
    visit(start, {start}, [], 0.0)
    return best


def independent_bellman_ford(case, start, end, period, weight, closed=frozenset(), factors=None):
    factors = factors or {}
    distances = {start: 0.0}
    node_count = len(case["nodes"])
    for _ in range(max(0, node_count - 1)):
        changed = False
        for edge in case["edges"]:
            if edge["id"] in closed or edge["from"] not in distances:
                continue
            cost = cost_of(edge, period, weight)
            if weight == "time":
                cost *= factors.get(edge["id"], 1.0)
            candidate = distances[edge["from"]] + cost
            if edge["to"] not in distances or candidate < distances[edge["to"]]:
                distances[edge["to"]] = candidate
                changed = True
        if not changed:
            break
    return distances.get(end)


def path_cost(case, edge_ids, period, weight, factors=None):
    factors = factors or {}
    by_id = {edge["id"]: edge for edge in case["edges"]}
    total = 0.0
    for edge_id in edge_ids:
        edge = by_id[edge_id]
        cost = cost_of(edge, period, weight)
        if weight == "time":
            cost *= factors.get(edge_id, 1.0)
        total += cost
    return total


def synthetic_scale_case(node_count):
    nodes = [
        {"id": f"n{i:02d}", "x_km": float(i % 8), "y_km": float(i // 8)}
        for i in range(node_count)
    ]
    edges = []

    def add(edge_id, source, target, index):
        edges.append(
            make_edge(
                edge_id,
                source,
                target,
                distance=1.0 + (index % 3) * 0.25,
                morning=1.0 + (index % 4) * 0.2,
                daytime=1.2 + (index % 3) * 0.2,
                evening=1.5 + (index % 5) * 0.2,
                night=0.8 + (index % 2) * 0.2,
            )
        )

    for index in range(node_count):
        nxt = (index + 1) % node_count
        add(f"ring_f_{index:02d}", f"n{index:02d}", f"n{nxt:02d}", index)
        add(f"ring_b_{index:02d}", f"n{nxt:02d}", f"n{index:02d}", index + 1)
    for index in range(0, node_count, 3):
        skip = (index + 2) % node_count
        add(f"skip_f_{index:02d}", f"n{index:02d}", f"n{skip:02d}", index + 2)
        add(f"skip_b_{index:02d}", f"n{skip:02d}", f"n{index:02d}", index + 3)
    return scenario_for_network(nodes, edges)


class ValidationTests(unittest.TestCase):
    def assert_invalid(self, case):
        with self.assertRaises(ValueError):
            validate_scenario(case)

    def test_valid_case_passes(self):
        self.assertIsNone(validate_scenario(valid_case()))

    def test_external_edge_control_shape_passes_without_coordinates_kind_or_seed(self):
        case = {
            "version": 2,
            "id": "edge_control_shape",
            "difficulty": "edge",
            "period": "morning",
            "deadline_minutes": 180,
            "nodes": [{"id": "A"}, {"id": "B"}, {"id": "D"}],
            "edges": [
                make_edge("A_B", "A", "B", distance=1, morning=2),
                make_edge("B_A", "B", "A", distance=1, morning=2),
                make_edge("B_D", "B", "D", distance=1, morning=2),
            ],
            "stations": [
                {"id": "a", "node_id": "A", "available": 6, "target": 0},
                {"id": "d", "node_id": "D", "available": 4, "target": 10},
            ],
            "trucks": [
                {"id": "v0", "start_node_id": "A", "capacity": 10, "initial_load": 0},
                {"id": "v1", "start_node_id": "B", "capacity": 10, "initial_load": 0},
            ],
            "events": [{"at_minute": 2, "edge_ids": ["B_D"]}],
        }
        self.assertIsNone(validate_scenario(case))

    def test_rejects_negative_and_nonfinite_numbers(self):
        mutations = []

        def negative_distance(case):
            case["edges"][0]["distance_km"] = -0.1

        def nan_travel(case):
            case["edges"][0]["travel_minutes"]["morning"] = float("nan")

        def infinite_deadline(case):
            case["deadline_minutes"] = float("inf")

        def negative_available_conserved(case):
            case["stations"][0]["available"] = -1
            case["stations"][1]["target"] = 3

        def nan_target(case):
            case["stations"][1]["target"] = float("nan")

        def negative_event_minute(case):
            case["events"] = [{"at_minute": -1, "edge_ids": ["ab"]}]

        def negative_initial_load(case):
            case["trucks"][0]["initial_load"] = -1
            case["stations"][0]["available"] = 7

        mutations.extend([
            ("negative_distance", negative_distance),
            ("nan_travel", nan_travel),
            ("infinite_deadline", infinite_deadline),
            ("negative_available", negative_available_conserved),
            ("nan_target", nan_target),
            ("negative_event_minute", negative_event_minute),
            ("negative_initial_load", negative_initial_load),
        ])
        for name, mutate in mutations:
            with self.subTest(name=name):
                case = valid_case()
                mutate(case)
                self.assert_invalid(case)

    def test_rejects_duplicate_ids(self):
        for name, collection, duplicate in [
            ("nodes", "nodes", {"id": "A", "x_km": 9, "y_km": 9}),
            ("edges", "edges", make_edge("ab", "A", "C")),
            ("stations", "stations", {"id": "sa", "node_id": "B", "kind": "business", "available": 0, "target": 0}),
            ("trucks", "trucks", {"id": "v0", "start_node_id": "B", "capacity": 10, "initial_load": 0}),
        ]:
            with self.subTest(name=name):
                case = valid_case()
                case[collection].append(duplicate)
                self.assert_invalid(case)

    def test_rejects_missing_references(self):
        mutations = []

        def edge_from(case):
            case["edges"][0]["from"] = "missing"

        def edge_to(case):
            case["edges"][0]["to"] = "missing"

        def station_node(case):
            case["stations"][0]["node_id"] = "missing"

        def truck_node(case):
            case["trucks"][0]["start_node_id"] = "missing"

        def event_edge(case):
            case["events"] = [{"at_minute": 1, "edge_ids": ["missing"]}]

        mutations.extend([
            ("edge_from", edge_from),
            ("edge_to", edge_to),
            ("station_node", station_node),
            ("truck_node", truck_node),
            ("event_edge", event_edge),
        ])
        for name, mutate in mutations:
            with self.subTest(name=name):
                case = valid_case()
                mutate(case)
                self.assert_invalid(case)

    def test_rejects_broken_conservation(self):
        case = valid_case()
        case["stations"][1]["target"] = 11
        self.assert_invalid(case)

    def test_initial_load_counts_toward_conservation(self):
        case = valid_case()
        case["trucks"][0]["initial_load"] = 2
        case["stations"][0]["available"] = 4
        self.assertIsNone(validate_scenario(case))

    def test_rejects_invalid_capacities(self):
        for name, capacity, initial_load in [
            ("zero_capacity", 0, 0),
            ("negative_capacity", -1, 0),
            ("overloaded", 10, 11),
            ("nonfinite_capacity", float("nan"), 0),
        ]:
            with self.subTest(name=name):
                case = valid_case()
                case["trucks"][0]["capacity"] = capacity
                case["trucks"][0]["initial_load"] = initial_load
                self.assert_invalid(case)

    def test_rejects_missing_or_invalid_time_profiles_and_ids(self):
        for name, mutate in [
            ("missing_profile", lambda case: case["edges"][0]["travel_minutes"].pop("night")),
            ("bad_period", lambda case: case.update({"period": "lunch"})),
            ("empty_node_id", lambda case: case["nodes"][0].update({"id": ""})),
            ("nonstring_edge_id", lambda case: case["edges"][0].update({"id": 3})),
        ]:
            with self.subTest(name=name):
                case = valid_case()
                mutate(case)
                self.assert_invalid(case)

    def test_disconnected_valid_stress_case_is_accepted(self):
        case = valid_case()
        case["nodes"].append({"id": "Z", "x_km": 20, "y_km": 20})
        case["stations"][1]["target"] = 5
        case["stations"].append({"id": "sz", "node_id": "Z", "kind": "leisure", "available": 0, "target": 5})
        self.assertIsNone(validate_scenario(case))
        graph = Graph(case)
        self.assertIsNone(graph.path("A", "Z", "morning"))


class PathTests(unittest.TestCase):
    def test_worked_example_reprice_after_closure_and_reopen(self):
        case = routing_case()
        graph = Graph(case)

        initial = graph.path("A", "D", "morning")
        self.assertEqual(["ab", "bd_fast"], initial["edge_ids"])
        self.assertAlmostEqual(6.0, initial["distance_km"])
        self.assertAlmostEqual(5.0, initial["minutes"])

        graph.update("close", ["bd_fast"])
        rerouted = graph.path("A", "D", "morning")
        self.assertEqual(["ab", "bc", "cd"], rerouted["edge_ids"])
        self.assertAlmostEqual(3.0, rerouted["distance_km"])
        self.assertAlmostEqual(8.0, rerouted["minutes"])
        self.assertEqual(["bc", "cd"], graph.path("B", "D", "morning")["edge_ids"])

        graph.update("open", ["bd_fast"])
        restored = graph.path("A", "D", "morning")
        self.assertEqual(["ab", "bd_fast"], restored["edge_ids"])
        self.assertEqual(set(), graph.closed)

    def test_traffic_factor_is_absolute_affects_time_and_not_distance_choice(self):
        case = valid_case()
        case["edges"] = [
            make_edge("direct", "A", "D", distance=1.0, morning=1.0),
            make_edge("ab", "A", "B", distance=1.5, morning=1.0),
            make_edge("bd", "B", "D", distance=1.5, morning=1.0),
        ]
        graph = Graph(case)
        self.assertEqual(1.0, graph.factors["direct"])
        self.assertEqual(["direct"], graph.path("A", "D", "morning", weight="distance")["edge_ids"])

        graph.update("traffic", ["direct"], factor=10.0)
        self.assertEqual(10.0, graph.factors["direct"])
        by_time = graph.path("A", "D", "morning", weight="time")
        self.assertEqual(["ab", "bd"], by_time["edge_ids"])
        by_distance = graph.path("A", "D", "morning", weight="distance")
        self.assertEqual(["direct"], by_distance["edge_ids"])
        self.assertAlmostEqual(10.0, by_distance["minutes"])

        graph.update("traffic", ["direct"], factor=1.0)
        restored = graph.path("A", "D", "morning", weight="time")
        self.assertEqual(["direct"], restored["edge_ids"])

    def test_time_profiles_are_period_specific(self):
        graph = Graph(routing_case())
        morning = graph.path("A", "D", "morning", weight="time")
        evening = graph.path("A", "D", "evening", weight="time")
        self.assertEqual(["ab", "bd_fast"], morning["edge_ids"])
        self.assertEqual(["ab", "bc", "cd"], evening["edge_ids"])

    def test_distance_and_time_weights_can_select_different_paths(self):
        case = valid_case()
        case["edges"] = [
            make_edge("short_slow", "A", "D", distance=1.0, morning=20.0),
            make_edge("ab", "A", "B", distance=3.0, morning=2.0),
            make_edge("bd", "B", "D", distance=3.0, morning=2.0),
        ]
        graph = Graph(case)
        self.assertEqual(["short_slow"], graph.path("A", "D", "morning", weight="distance")["edge_ids"])
        self.assertEqual(["ab", "bd"], graph.path("A", "D", "morning", weight="time")["edge_ids"])
        distance_result = graph.path("A", "D", "morning", weight="distance")
        self.assertAlmostEqual(1.0, distance_result["distance_km"])
        self.assertAlmostEqual(20.0, distance_result["minutes"])

    def test_directed_edges_and_unreachable_pairs(self):
        graph = Graph(routing_case())
        self.assertIsNone(graph.path("D", "A", "morning"))
        graph.update("close", ["bd_fast"])
        self.assertIsNone(graph.path("D", "A", "morning"))

    def test_same_start_and_end_is_empty_path(self):
        graph = Graph(routing_case())
        result = graph.path("A", "A", "morning")
        self.assertEqual([], result["edge_ids"])
        self.assertEqual(0.0, result["distance_km"])
        self.assertEqual(0.0, result["minutes"])
        self.assertEqual(["A"], result["expanded"])

    def test_deterministic_tie_uses_edge_id_order_independent_of_input_order(self):
        def tie_case(edge_order):
            case = valid_case()
            edges = [
                make_edge("z_sa", "A", "B", distance=1, morning=1),
                make_edge("y_bt", "B", "D", distance=1, morning=1),
                make_edge("a_sc", "A", "C", distance=1, morning=1),
                make_edge("b_ct", "C", "D", distance=1, morning=1),
            ]
            case["edges"] = [edges[index] for index in edge_order]
            return case

        forward = Graph(tie_case([0, 1, 2, 3])).path("A", "D", "morning")
        reverse = Graph(tie_case([3, 2, 1, 0])).path("A", "D", "morning")
        self.assertEqual(["a_sc", "b_ct"], forward["edge_ids"])
        self.assertEqual(forward["edge_ids"], reverse["edge_ids"])

    def test_zero_cost_edges_do_not_hang(self):
        case = valid_case()
        case["edges"] = [
            make_edge("ab_zero", "A", "B", distance=0.0, morning=0.0),
            make_edge("ba_zero", "B", "A", distance=0.0, morning=0.0),
            make_edge("bd", "B", "D", distance=1.0, morning=1.0),
        ]
        graph = Graph(case)
        result = graph.path("A", "D", "morning")
        self.assertEqual(["ab_zero", "bd"], result["edge_ids"])
        self.assertAlmostEqual(1.0, result["minutes"])

    def test_cache_returns_fresh_results_and_updates_invalidate(self):
        graph = Graph(routing_case())
        first = graph.path("A", "D", "morning")
        first["edge_ids"].append("corrupt")
        first["expanded"].clear()
        second = graph.path("A", "D", "morning")
        self.assertEqual(["ab", "bd_fast"], second["edge_ids"])
        self.assertNotEqual([], second["expanded"])

        graph.update("close", ["bd_fast"])
        self.assertEqual(["ab", "bc", "cd"], graph.path("A", "D", "morning")["edge_ids"])
        graph.update("traffic", ["bc"], factor=100.0)
        self.assertEqual(["ad_avoid"], graph.path("A", "D", "morning")["edge_ids"])
        graph.update("open", ["bd_fast"])
        self.assertEqual(["ab", "bd_fast"], graph.path("A", "D", "morning")["edge_ids"])

    def test_unreachable_cache_is_invalidated_by_reopen(self):
        case = valid_case()
        case["edges"] = [make_edge("ad", "A", "D", distance=1.0, morning=1.0)]
        graph = Graph(case)
        self.assertEqual(["ad"], graph.path("A", "D", "morning")["edge_ids"])
        graph.update("close", ["ad"])
        self.assertIsNone(graph.path("A", "D", "morning"))
        self.assertIsNone(graph.path("A", "D", "morning"))
        graph.update("open", ["ad"])
        self.assertEqual(["ad"], graph.path("A", "D", "morning")["edge_ids"])

    def test_scenario_events_do_not_close_edges_presciently(self):
        case = routing_case()
        case["events"] = [{"at_minute": 1, "edge_ids": ["bd_fast"]}]
        graph = Graph(case)
        result = graph.path("A", "D", "morning")
        self.assertEqual(["ab", "bd_fast"], result["edge_ids"])
        self.assertEqual(set(), graph.closed)

    def test_invalid_update_is_atomic(self):
        graph = Graph(routing_case())
        with self.assertRaises(ValueError):
            graph.update("close", ["bd_fast", "missing"])
        self.assertNotIn("bd_fast", graph.closed)
        self.assertEqual(["ab", "bd_fast"], graph.path("A", "D", "morning")["edge_ids"])

    def test_no_global_mutable_stale_cache_between_graph_instances(self):
        case = routing_case()
        first = Graph(case)
        second = Graph(case)
        self.assertEqual(["ab", "bd_fast"], first.path("A", "D", "morning")["edge_ids"])
        self.assertEqual(["ab", "bd_fast"], second.path("A", "D", "morning")["edge_ids"])
        first.update("close", ["bd_fast"])
        self.assertEqual(["ab", "bc", "cd"], first.path("A", "D", "morning")["edge_ids"])
        self.assertEqual(["ab", "bd_fast"], second.path("A", "D", "morning")["edge_ids"])

    def test_update_and_path_reject_invalid_inputs(self):
        graph = Graph(routing_case())
        for kind, edge_ids, factor in [
            ("close", ["missing"], 1.0),
            ("open", ["missing"], 1.0),
            ("close", [], 1.0),
            ("close", "ab", 1.0),
            ("traffic", ["ab"], -1.0),
            ("traffic", ["ab"], float("inf")),
            ("unknown", ["ab"], 1.0),
        ]:
            with self.subTest(kind=kind, edge_ids=edge_ids, factor=factor):
                with self.assertRaises(ValueError):
                    graph.update(kind, edge_ids, factor=factor)
        with self.assertRaises(ValueError):
            graph.path("missing", "D", "morning")
        with self.assertRaises(ValueError):
            graph.path("A", "missing", "morning")
        with self.assertRaises(ValueError):
            graph.path("A", "D", "lunch")
        with self.assertRaises(ValueError):
            graph.path("A", "D", "morning", weight="unknown")


class IndependentPathVerificationTests(unittest.TestCase):
    def random_eight_node_case(self):
        rng = random.Random(1208)
        node_count = 8
        nodes = [
            {"id": f"n{i}", "x_km": float(i % 4), "y_km": float(i // 4)}
            for i in range(node_count)
        ]
        edges = []
        seen_pairs = set()

        def add(source, target, distance, minutes):
            if (source, target) in seen_pairs:
                return
            seen_pairs.add((source, target))
            edge_id = f"e{len(edges):02d}_{source}_{target}"
            edges.append(make_edge(edge_id, source, target, distance=distance, morning=minutes))

        for index in range(node_count):
            add(f"n{index}", f"n{(index + 1) % node_count}", 1.0, 1.0)
            add(f"n{(index + 1) % node_count}", f"n{index}", 1.2, 1.1)
        for source in range(node_count):
            for target in range(node_count):
                if source != target and rng.random() < 0.12:
                    add(
                        f"n{source}",
                        f"n{target}",
                        float(rng.randint(0, 4)),
                        float(rng.randint(0, 5)),
                    )
        return scenario_for_network(nodes, edges)

    def test_random_eight_node_paths_match_independent_brute_force(self):
        case = self.random_eight_node_case()
        graph = Graph(case)
        for weight in ("time", "distance"):
            for start, end in (("n0", "n7"), ("n3", "n6"), ("n7", "n0")):
                with self.subTest(weight=weight, start=start, end=end):
                    expected = brute_force_simple_path(case, start, end, "morning", weight)
                    result = graph.path(start, end, "morning", weight=weight)
                    if expected is None:
                        self.assertIsNone(result)
                    else:
                        self.assertIsNotNone(result)
                        self.assertEqual(list(expected[1]), result["edge_ids"])
                        self.assertAlmostEqual(expected[0], path_cost(case, result["edge_ids"], "morning", weight))

    def test_random_eight_node_repriced_paths_match_brute_force_after_updates(self):
        case = self.random_eight_node_case()
        graph = Graph(case)
        closed = {case["edges"][0]["id"], case["edges"][2]["id"]}
        factors = {case["edges"][3]["id"]: 2.0}
        graph.update("close", sorted(closed))
        graph.update("traffic", sorted(factors), factor=2.0)
        for weight in ("time", "distance"):
            for start, end in (("n0", "n7"), ("n3", "n6"), ("n7", "n0")):
                with self.subTest(weight=weight, start=start, end=end):
                    expected = brute_force_simple_path(
                        case, start, end, "morning", weight, closed=closed, factors=factors
                    )
                    result = graph.path(start, end, "morning", weight=weight)
                    if expected is None:
                        self.assertIsNone(result)
                    else:
                        self.assertIsNotNone(result)
                        self.assertEqual(list(expected[1]), result["edge_ids"])
                        self.assertAlmostEqual(
                            expected[0],
                            path_cost(case, result["edge_ids"], "morning", weight, factors=factors),
                        )

    def test_scale_cases_8_24_64_match_independent_relaxation(self):
        for node_count in (8, 24, 64):
            case = synthetic_scale_case(node_count)
            graph = Graph(case)
            pairs = [
                ("n00", f"n{node_count - 1:02d}"),
                ("n01", f"n{node_count // 2:02d}"),
                (f"n{node_count - 1:02d}", "n00"),
            ]
            for weight in ("time", "distance"):
                for start, end in pairs:
                    with self.subTest(nodes=node_count, weight=weight, start=start, end=end):
                        result = graph.path(start, end, "evening", weight=weight)
                        expected = independent_bellman_ford(case, start, end, "evening", weight)
                        self.assertIsNotNone(result)
                        self.assertIsNotNone(expected)
                        self.assertAlmostEqual(expected, path_cost(case, result["edge_ids"], "evening", weight))

    def test_repeated_pair_lookup_at_64_nodes_is_fast_and_consistent(self):
        case = synthetic_scale_case(64)
        graph = Graph(case)
        expected = graph.path("n00", "n32", "morning")["edge_ids"]
        started = time.perf_counter()
        for _ in range(500):
            result = graph.path("n00", "n32", "morning")
            self.assertEqual(expected, result["edge_ids"])
        elapsed = time.perf_counter() - started
        self.assertLess(elapsed, 2.0)


@unittest.skipUnless(EXTERNAL_ZIP.exists(), "supplied external benchmarks_v2.zip is not present")
class ExternalV2FixtureTests(unittest.TestCase):
    def load_case(self, archive, name):
        with zipfile.ZipFile(archive) as zf:
            return json.loads(zf.read(f"benchmarks_v2/cases/{name}").decode("utf-8"))

    def test_external_edge_control_fixtures_validate(self):
        with zipfile.ZipFile(EXTERNAL_ZIP) as zf:
            names = sorted(
                name for name in zf.namelist()
                if name.startswith("benchmarks_v2/cases/edge_") and name.endswith(".json")
            )
            self.assertEqual(9, len(names))
            for name in names:
                with self.subTest(name=name):
                    case = json.loads(zf.read(name).decode("utf-8"))
                    self.assertIsNone(validate_scenario(case))
                    Graph(case)

    def test_external_scale_fixtures_validate_and_route_at_8_24_64_nodes(self):
        for filename, node_count, first, last in [
            ("easy_daytime_s100.json", 8, "n000", "n007"),
            ("medium_daytime_s100.json", 24, "n000", "n023"),
            ("hard_daytime_s100.json", 64, "n000", "n063"),
        ]:
            with self.subTest(filename=filename):
                case = self.load_case(EXTERNAL_ZIP, filename)
                self.assertEqual(node_count, len(case["nodes"]))
                self.assertIsNone(validate_scenario(case))
                graph = Graph(case)
                for weight in ("time", "distance"):
                    result = graph.path(first, last, case["period"], weight=weight)
                    self.assertIsNotNone(result)
                    expected = independent_bellman_ford(case, first, last, case["period"], weight)
                    self.assertIsNotNone(expected)
                    self.assertAlmostEqual(expected, path_cost(case, result["edge_ids"], case["period"], weight))
                    self.assertTrue(all(math.isfinite(value) for value in (result["distance_km"], result["minutes"])))


if __name__ == "__main__":
    unittest.main()
