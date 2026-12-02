"""Hand-solvable witnesses at the routing, simulation and replay boundaries."""

import json
import math
import unittest
from itertools import product
from pathlib import Path

from backend.graph import Graph, validate_scenario
from backend.simulation import Simulation
from benchmarks.validator import validate


JUNCTION = Path(__file__).resolve().parents[1] / "benchmarks/scenarios/junction.json"


def junction():
    return json.loads(JUNCTION.read_text(encoding="utf-8"))


def entries(snapshot):
    return [(row["edge_id"], row["minute"]) for row in snapshot["trace"] if row["type"] == "enter"]


def leg(kind, edge_id, minute):
    return {"type": kind, "truck_id": "v0", "edge_id": edge_id, "minute": minute}


def all_pairs(case, period, weight, closed, factors):
    nodes = [node["id"] for node in case["nodes"]]
    costs = {(a, b): 0 if a == b else math.inf for a, b in product(nodes, repeat=2)}
    for edge in case["edges"]:
        if edge["id"] in closed:
            continue
        minutes = edge["travel_minutes"][period] * factors.get(edge["id"], 1)
        cost = minutes if weight == "time" else edge["distance_km"]
        pair = (edge["from"], edge["to"])
        costs[pair] = min(costs[pair], cost)
    for via, start, end in product(nodes, repeat=3):
        costs[start, end] = min(costs[start, end], costs[start, via] + costs[via, end])
    return costs


class RoutingAndReplayTests(unittest.TestCase):
    def test_junction_all_pairs_match_independent_relaxation_across_revisions(self):
        case = junction()
        graph = Graph(case)
        factors = {"BC": 0.125, "CD": 0.125}
        revisions = [
            (None, [], set(), {}),
            ("traffic", ["BC", "CD"], set(), factors),
            ("close", ["BD", "CD"], {"BD", "CD"}, factors),
            ("open", ["CD"], {"BD"}, factors),
        ]
        for kind, ids, closed, expected_factors in revisions:
            if kind:
                graph.update(kind, ids, 0.125 if kind == "traffic" else 1)
            for period, weight in product(("morning", "daytime", "evening", "night"), ("time", "distance")):
                field = "minutes" if weight == "time" else "distance_km"
                for (start, end), expected in all_pairs(case, period, weight, closed, expected_factors).items():
                    with self.subTest(kind=kind, period=period, weight=weight, start=start, end=end):
                        path = graph.path(start, end, period, weight)
                        if math.isinf(expected):
                            self.assertIsNone(path)
                        else:
                            self.assertIsNotNone(path)
                            self.assertAlmostEqual(path[field], expected)

    def test_scaled_bound_and_cached_costs_on_a_geometric_detour(self):
        case = junction()
        nodes = [{"id": name, "x_km": x, "y_km": 0} for name, x in
                 [("S", 0), ("X", -9), ("T", 1)]]
        case["edges"] = [
            {"id": a + b, "from": a, "to": b, "distance_km": km,
             "travel_minutes": dict.fromkeys(("morning", "daytime", "evening", "night"), minutes)}
            for a, b, km, minutes in [("S", "T", 4, 6), ("S", "X", 0.5, 9), ("X", "T", 0.75, 10)]
        ]
        case.update(stations=[], trucks=[])
        for isolated in ({"id": "I", "x_km": 7, "y_km": 0}, {"id": "I"}):
            with self.subTest(isolated=isolated):
                graph = Graph({**case, "nodes": [*nodes, isolated]})
                self.assertIsNone(graph.path("I", "T", "morning"))
                for factor in (1, 0.1, 0.2, 1):
                    graph.update("traffic", ["SX", "XT"], factor)
                    for weight in ("time", "distance"):
                        with self.subTest(factor=factor, weight=weight):
                            path = graph.path("S", "T", "morning", weight)
                            detour = weight == "distance" or 19 * factor < 6
                            self.assertEqual(path["edge_ids"], ["SX", "XT"] if detour else ["ST"])
                            self.assertAlmostEqual(path["minutes"], 19 * factor if detour else 6)
                            self.assertAlmostEqual(path["distance_km"], 1.25 if detour else 4)

    def test_unmatched_station_target_cannot_certify_empty_trace(self):
        case = junction()
        for station in case["stations"]:
            station["target"] = station["available"] - (station["id"] == "yard")
        with self.assertRaises(ValueError):
            validate_scenario(case)
        replay = validate(case, [])
        self.assertEqual((replay["valid"], replay["complete"]), (False, False), replay)

    def test_original_junction_declares_the_provider_distance_model(self):
        self.assertEqual(junction().get("distance_model"), "weighted_graph")


class ExecutionTests(unittest.TestCase):
    def setUp(self):
        self.case = junction()

    def replay(self, final):
        result = validate(self.case, final["trace"])
        self.assertTrue(result["valid"], result["errors"])
        self.assertEqual(result["inventory"], final["inventory"])
        self.assertEqual(result["loads"], {v["id"]: v["load"] for v in final["vehicles"]})
        self.assertEqual(result["remaining"], final["metrics"]["remaining"])
        self.assertEqual(result["deadline_ok"], final["metrics"]["deadline_ok"])
        for metric in ("distance_km", "makespan_minutes"):
            self.assertAlmostEqual(result[metric], final["metrics"][metric], msg=metric)
        return result

    def test_closure_and_repricing_preserve_the_loaded_traversal(self):
        sim = Simulation(self.case)
        self.assertEqual(sim.snapshot()["metrics"]["balanced"], 1)
        before = sim.step(1)
        after = sim.event("close", ["BD", "DB"])
        repriced = sim.event("traffic", ["AB"], 0.25)
        for state in (before, after, repriced):
            van = next(v for v in state["vehicles"] if v["id"] == "v0")
            self.assertEqual((van["edge_id"], van["progress"], van["eta"], van["load"]),
                             ("AB", 0.5, 2, 6))
            self.assertEqual(state["inventory"], {"home": 44, "campus": 30, "yard": 70})
            self.assertEqual(state["metrics"]["balanced"], 2)
            self.assertEqual((state["metrics"]["distance_km"], state["metrics"]["makespan_minutes"],
                              state["metrics"]["traveled_km"]), (1, 2, 0.5))
            self.assertEqual(state["trace"][:len(before["trace"])], before["trace"])
        final = sim.run()
        self.assertEqual(final["metrics"]["balanced"], 3)
        self.assertEqual(entries(final), [("AB", 0), ("BC", 2), ("CD", 4)])
        services = [(r["station_id"], r["pickup"], r["drop"], r["minute"])
                    for r in final["trace"] if r["type"] == "service"]
        self.assertEqual(services, [("home", 6, 0, 0), ("campus", 0, 6, 6)])
        replay = self.replay(final)
        self.assertTrue(replay["complete"] and replay["deadline_ok"])
        self.assertAlmostEqual(replay["distance_km"], 3.6)
        self.assertAlmostEqual(final["metrics"]["traveled_km"], replay["distance_km"])
        self.assertEqual(replay["makespan_minutes"], 6)

    def test_traffic_reduction_on_unused_detour_recovers_a_deadline(self):
        self.case["deadline_minutes"] = 7
        for edge in self.case["edges"]:
            if edge["id"] in {"BD", "BC", "CD"}:
                edge["travel_minutes"]["morning"] = 8 if edge["id"] == "BD" else 5
        sim = Simulation(self.case)
        self.assertEqual(sim.step(1)["metrics"]["planned_makespan_minutes"], 10)
        updated = sim.event("traffic", ["BC", "CD"], 0.25)
        witness = updated["trace"] + [
            leg("exit", "AB", 2), leg("enter", "BC", 2), leg("exit", "BC", 3.25),
            leg("enter", "CD", 3.25), leg("exit", "CD", 4.5),
            {"type": "service", "truck_id": "v0", "id": "witness-drop", "station_id": "campus",
             "pickup": 0, "drop": 6, "minute": 4.5},
        ]
        feasible = validate(self.case, witness)
        self.assertTrue(feasible["valid"] and feasible["complete"] and feasible["deadline_ok"], feasible)
        final = sim.run()
        self.assertTrue(self.replay(final)["deadline_ok"], entries(final))
        self.assertEqual(entries(final), [("AB", 0), ("BC", 2), ("CD", 3.25)])
        self.assertEqual((final["status"], final["minute"]), ("complete", 4.5))

    def test_blocked_van_keeps_six_until_a_route_reopens(self):
        sim = Simulation(self.case)
        sim.step(1)
        sim.event("close", ["BD", "CD"])
        stalled = sim.run()
        replay = self.replay(stalled)
        self.assertEqual((stalled["status"], replay["complete"], replay["remaining"]),
                         ("incomplete", False, 6))
        self.assertEqual(replay["loads"], {"v0": 6, "v1": 0})
        self.assertEqual(entries(stalled), [("AB", 0)])
        self.assertEqual((replay["distance_km"], replay["makespan_minutes"]), (1, 2))
        sim.event("open", ["CD"])
        final = sim.run()
        self.assertEqual(final["trace"][:len(stalled["trace"])], stalled["trace"])
        self.assertEqual(entries(final), [("AB", 0), ("BC", 2), ("CD", 4)])
        self.assertTrue(self.replay(final)["complete"])

    def test_isolated_stations_leave_a_legal_empty_trace_with_outstanding_demand(self):
        self.case["edges"] = []
        final = Simulation(self.case).run()
        replay = self.replay(final)
        self.assertEqual((final["status"], final["trace"]), ("incomplete", []))
        self.assertEqual((replay["complete"], replay["deadline_ok"], replay["remaining"]),
                         (False, True, 6))

    def test_scheduled_arrival_tie_and_exact_deadline(self):
        self.case["events"] = [{"at_minute": 2, "edge_ids": ["BD"]}]
        for deadline, status in [(5, "late"), (6, "complete")]:
            with self.subTest(deadline=deadline):
                self.case["deadline_minutes"] = deadline
                direct = Simulation(self.case).run()
                sim = Simulation(self.case)
                sim.step(0.75)
                sim.step(1.25)
                final = sim.step(4)
                self.assertEqual(final["trace"], direct["trace"])
                self.assertEqual(entries(final), [("AB", 0), ("BC", 2), ("CD", 4)])
                tied = [r["type"] for r in final["trace"] if r["minute"] == 2]
                self.assertLess(tied.index("road"), tied.index("enter"))
                replay = self.replay(final)
                self.assertEqual((replay["complete"], replay["deadline_ok"]), (True, deadline == 6))
                self.assertEqual((final["status"], replay["makespan_minutes"]), (status, 6))

    def test_manual_closure_at_a_published_arrival_boundary_replays(self):
        sim = Simulation(self.case)
        prefix = sim.step(2)
        sim.event("close", ["BD"])
        final = sim.run()
        self.assertEqual(final["trace"][:len(prefix["trace"])], prefix["trace"])
        expected = [("AB", 0), ("BD", 2)] if ("BD", 2) in entries(prefix) else [
            ("AB", 0), ("BC", 2), ("CD", 4)]
        self.assertEqual(entries(final), expected)
        self.assertTrue(self.replay(final)["complete"])

    def test_deadline_overrun_keeps_in_flight_delivery_running_until_unload(self):
        self.case["deadline_minutes"] = 2
        self.case["events"] = [{"at_minute": 1, "edge_ids": ["BD", "DB"]}]
        sim = Simulation(self.case)
        moving = sim.step(3)
        self.assertEqual((moving["status"], moving["metrics"]["deadline_ok"],
                          moving["metrics"]["remaining"]), ("running", False, 6))
        final = sim.step(3)
        replay = self.replay(final)
        self.assertEqual((final["status"], replay["remaining"], replay["deadline_ok"]), ("late", 0, False))

    def test_unused_future_closure_preserves_on_time_result(self):
        self.case["events"] = [{"at_minute": 20, "edge_ids": ["BD"]}]
        final = Simulation(self.case).run()
        self.assertEqual(entries(final), [("AB", 0), ("BD", 2)])
        replay = self.replay(final)
        self.assertEqual((final["status"], replay["makespan_minutes"]), ("complete", 4))

    def test_two_vans_share_twelve_scooters_at_simultaneous_services(self):
        for station in self.case["stations"]:
            if station["id"] == "home":
                station["available"] += 6
            if station["id"] == "campus":
                station["target"] += 6
        self.case["trucks"] = [{**v, "start_node_id": "A"} for v in reversed(self.case["trucks"])]
        for duration in (2, 0):
            with self.subTest(edge_minutes=duration):
                self.case["deadline_minutes"] = 4 if duration else 2
                for edge in self.case["edges"]:
                    if edge["id"] in {"AB", "BD"}:
                        edge["travel_minutes"]["morning"] = duration
                final = Simulation(self.case).run()
                replay = self.replay(final)
                self.assertTrue(replay["complete"] and replay["deadline_ok"])
                services = [r for r in final["trace"] if r["type"] == "service"]
                self.assertEqual(len({r["id"] for r in services}), 4)
                finish = 2 * duration
                for minute, station, quantity in [(0, "home", "pickup"), (finish, "campus", "drop")]:
                    tied = [r for r in services if r["minute"] == minute and r["station_id"] == station]
                    self.assertEqual([r["truck_id"] for r in tied], ["v0", "v1"])
                    self.assertEqual(sum(r[quantity] for r in tied), 12)
                self.assertEqual((replay["distance_km"], replay["makespan_minutes"]), (4, finish))
