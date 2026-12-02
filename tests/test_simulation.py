import copy
import heapq
import sys
import types
import unittest
from unittest.mock import patch

from backend.simulation import Simulation


EPS = 1e-7


def edge(edge_id, source, target, distance, minutes):
    return {
        "id": edge_id,
        "from": source,
        "to": target,
        "distance_km": distance,
        "travel_minutes": {
            "morning": minutes,
            "daytime": minutes,
            "evening": minutes,
            "night": minutes,
        },
    }


class MockGraph:
    """Small contract-compatible directed graph test double."""

    def __init__(self, case):
        self.case = copy.deepcopy(case)
        self.edges = {item["id"]: copy.deepcopy(item) for item in case["edges"]}
        self.closed = set()
        self.factors = {}
        self.updates = []

    def update(self, kind, edge_ids, factor=1.0):
        unknown = [edge_id for edge_id in edge_ids if edge_id not in self.edges]
        if unknown:
            raise ValueError(f"unknown edge ids: {unknown}")
        self.updates.append((kind, list(edge_ids), factor))
        if kind == "close":
            self.closed.update(edge_ids)
        elif kind == "open":
            self.closed.difference_update(edge_ids)
        elif kind == "traffic":
            for edge_id in edge_ids:
                self.factors[edge_id] = factor
        else:
            raise ValueError(f"unknown update kind {kind}")

    def _minutes(self, edge_id):
        item = self.edges[edge_id]
        return item["travel_minutes"][self.case.get("period", "daytime")] * self.factors.get(edge_id, 1.0)

    def path(self, start, end, period, weight="time"):
        if start == end:
            return {"edge_ids": [], "distance_km": 0.0, "minutes": 0.0, "expanded": [start]}
        adjacency = {}
        for item in self.case["edges"]:
            adjacency.setdefault(item["from"], []).append(item["id"])
        queue = [(0.0, 0, start)]
        counter = 0
        best = {start: 0.0}
        previous = {}
        expanded = []
        while queue:
            cost, _, node = heapq.heappop(queue)
            if cost != best.get(node):
                continue
            expanded.append(node)
            if node == end:
                break
            for edge_id in adjacency.get(node, []):
                if edge_id in self.closed:
                    continue
                item = self.edges[edge_id]
                edge_cost = self._minutes(edge_id) if weight == "time" else item["distance_km"]
                new_cost = cost + edge_cost
                target = item["to"]
                if new_cost < best.get(target, float("inf")):
                    best[target] = new_cost
                    previous[target] = (node, edge_id)
                    counter += 1
                    heapq.heappush(queue, (new_cost, counter, target))
        if end not in previous:
            return None
        edge_ids = []
        node = end
        while node != start:
            node, edge_id = previous[node]
            edge_ids.append(edge_id)
        edge_ids.reverse()
        distance = sum(self.edges[edge_id]["distance_km"] for edge_id in edge_ids)
        minutes = sum(self._minutes(edge_id) for edge_id in edge_ids)
        return {"edge_ids": edge_ids, "distance_km": distance, "minutes": minutes, "expanded": expanded}


class RecordingPlanner:
    def __init__(self, responder):
        self.responder = responder
        self.calls = []

    def __call__(self, case, graph, inventory, vehicles, algorithm="hill", seed=0, budget=60):
        call = {
            "inventory": copy.deepcopy(inventory),
            "vehicles": copy.deepcopy(vehicles),
            "closed": set(graph.closed),
            "factors": dict(graph.factors),
            "algorithm": algorithm,
            "seed": seed,
            "budget": budget,
        }
        self.calls.append(call)
        if callable(self.responder):
            outcome = self.responder(case, graph, inventory, vehicles, len(self.calls))
        else:
            outcome = self.responder
        if isinstance(outcome, dict):
            result = copy.deepcopy(outcome)
        else:
            routes, unassigned = outcome
            result = {"routes": copy.deepcopy(routes), "inspector": {"unassigned": unassigned}}
        inspector = result.setdefault("inspector", {})
        inspector.setdefault("algorithm", algorithm)
        inspector.setdefault("latency_ms", 0.01)
        inspector.setdefault("history", [{"iteration": 0, "distance_km": 0.0, "makespan_minutes": 0.0, "accepted": True}])
        inspector.setdefault("expanded", [])
        inspector.setdefault("unassigned", 0)
        return result


def make_sim(case, graph, planner, **kwargs):
    graph_module = types.ModuleType("backend.graph")
    graph_module.Graph = lambda supplied_case: graph
    solver_module = types.ModuleType("backend.solver")
    solver_module.plan = planner
    with patch.dict(sys.modules, {"backend.graph": graph_module, "backend.solver": solver_module}):
        return Simulation(case, **kwargs)


def worked_case(deadline=30.0, events=None, direct_minutes=10.0, alt_minutes=4.0):
    if events is None:
        events = [{"at_minute": 5.0, "edge_ids": ["B-D"]}]
    return {
        "version": 2,
        "id": "worked",
        "difficulty": "test",
        "period": "daytime",
        "deadline_minutes": deadline,
        "seed": 0,
        "nodes": [
            {"id": "A", "x_km": 0.0, "y_km": 0.0},
            {"id": "B", "x_km": 1.0, "y_km": 0.0},
            {"id": "C", "x_km": 1.0, "y_km": 1.0},
            {"id": "D", "x_km": 2.0, "y_km": 0.0},
        ],
        "edges": [
            edge("A-B", "A", "B", 2.0, 10.0),
            edge("B-D", "B", "D", 3.0, direct_minutes),
            edge("B-C", "B", "C", 1.0, alt_minutes),
            edge("C-D", "C", "D", 1.0, alt_minutes),
        ],
        "stations": [
            {"id": "sA", "node_id": "A", "kind": "depot", "available": 0, "target": 0},
            {"id": "sD", "node_id": "D", "kind": "leisure", "available": 0, "target": 6},
        ],
        "trucks": [{"id": "v1", "start_node_id": "A", "capacity": 10, "initial_load": 6}],
        "events": events,
    }


def initial_worked_routes():
    return [
        {
            "truck_id": "v1",
            "stops": [{"station_id": "sD", "pickup": 0, "drop": 6, "edge_ids": ["A-B", "B-D"]}],
        }
    ]


def build_worked_sim(deadline=30.0, events=None, direct_minutes=10.0, alt_minutes=4.0):
    case = worked_case(deadline=deadline, events=events, direct_minutes=direct_minutes, alt_minutes=alt_minutes)
    graph = MockGraph(case)
    planner = RecordingPlanner((initial_worked_routes(), 0))
    return make_sim(case, graph, planner), case, graph, planner


def trace_metrics(case, trace):
    distances = {item["id"]: item["distance_km"] for item in case["edges"]}
    distance = sum(distances[record["edge_id"]] for record in trace if record["type"] == "exit")
    makespan = max([record["minute"] for record in trace if record["type"] in {"exit", "service"}] or [0.0])
    return distance, makespan


def without_latency(value):
    if isinstance(value, dict):
        return {key: without_latency(item) for key, item in value.items() if key != "latency_ms"}
    if isinstance(value, list):
        return [without_latency(item) for item in value]
    return value


class SimulationRegressionTests(unittest.TestCase):
    def test_worked_example_preserves_mid_edge_load_and_unloads_once(self):
        sim, case, graph, planner = build_worked_sim()

        sim.step(4.0)
        mid = sim.step(1.0)

        self.assertEqual(mid["minute"], 5.0)
        self.assertEqual(mid["status"], "running")
        vehicle = mid["vehicles"][0]
        self.assertEqual(vehicle["id"], "v1")
        self.assertEqual(vehicle["node"], "A")
        self.assertEqual(vehicle["edge_id"], "A-B")
        self.assertAlmostEqual(vehicle["progress"], 0.5)
        self.assertEqual(vehicle["load"], 6)
        self.assertEqual(vehicle["destination"], "sD")
        self.assertEqual(vehicle["eta"], 10.0)
        self.assertEqual(mid["inventory"]["sD"], 0)
        self.assertEqual(mid["closed"], ["B-D"])

        self.assertEqual(len(mid["routes"]), 1)
        self.assertEqual(mid["routes"][0]["stops"][0]["edge_ids"], ["B-C", "C-D"])
        self.assertEqual(mid["routes"][0]["stops"][0]["drop"], 6)
        self.assertEqual(len(mid["incidents"]), 1)
        incident = mid["incidents"][0]
        self.assertEqual(incident["mode"], "local")
        self.assertGreaterEqual(incident["latency_ms"], 0.0)
        self.assertEqual(incident["old_routes"][0]["stops"][0]["edge_ids"], ["B-D"])
        self.assertEqual(incident["new_routes"][0]["stops"][0]["edge_ids"], ["B-C", "C-D"])

        final = sim.run()
        self.assertEqual(final["status"], "complete")
        self.assertEqual(final["minute"], 18.0)
        self.assertEqual(final["inventory"]["sD"], 6)
        self.assertEqual(final["metrics"]["remaining"], 0)
        self.assertTrue(final["metrics"]["balanced"])
        self.assertTrue(final["metrics"]["deadline_ok"])

        enters = [record for record in final["trace"] if record["type"] == "enter"]
        exits = [record for record in final["trace"] if record["type"] == "exit"]
        services = [record for record in final["trace"] if record["type"] == "service"]
        self.assertEqual([record["edge_id"] for record in enters], ["A-B", "B-C", "C-D"])
        self.assertEqual([record["edge_id"] for record in exits], ["A-B", "B-C", "C-D"])
        self.assertEqual(len(services), 1)
        self.assertEqual(services[0]["station_id"], "sD")
        self.assertEqual(services[0]["drop"], 6)
        self.assertEqual(services[0]["pickup"], 0)
        self.assertEqual(services[0]["minute"], 18.0)
        self.assertEqual(len({record["id"] for record in services}), 1)

        distance, makespan = trace_metrics(case, final["trace"])
        self.assertAlmostEqual(final["metrics"]["distance_km"], distance)
        self.assertAlmostEqual(final["metrics"]["makespan_minutes"], makespan)
        self.assertAlmostEqual(final["metrics"]["planned_distance_km"], final["metrics"]["distance_km"])
        self.assertAlmostEqual(final["metrics"]["planned_makespan_minutes"], final["metrics"]["makespan_minutes"])

    def test_committed_inflight_edge_counts_distance_and_price_from_entry(self):
        case = self.traffic_case()
        routes = [{"truck_id": "v1", "stops": [{"station_id": "sC", "pickup": 0, "drop": 0, "edge_ids": ["A-B", "B-C"]}]}]
        sim = make_sim(case, MockGraph(case), RecordingPlanner((routes, 0)))
        snapshot = sim.step(1.0)
        self.assertEqual(snapshot["metrics"]["distance_km"], 2.0)
        self.assertEqual(snapshot["metrics"]["makespan_minutes"], 10.0)
        self.assertEqual(snapshot["metrics"]["planned_distance_km"], 3.0)
        self.assertEqual(snapshot["metrics"]["planned_makespan_minutes"], 15.0)

    def test_run_and_arbitrary_step_partition_agree(self):
        run_sim, _, _, _ = build_worked_sim()
        stepped_sim, _, _, _ = build_worked_sim()

        run_final = run_sim.run()
        for minutes in [2.25, 1.5, 1.25, 4.0, 3.5, 20.0]:
            stepped_final = stepped_sim.step(minutes)

        keys = ["minute", "status", "inventory", "vehicles", "routes", "trace", "closed", "traffic", "metrics", "incidents"]
        for key in keys:
            self.assertEqual(without_latency(stepped_final[key]), without_latency(run_final[key]), key)

    def post_completion_closure_case(self):
        case = {
            "version": 2,
            "id": "post-completion-closure",
            "difficulty": "test",
            "period": "daytime",
            "deadline_minutes": 50.0,
            "seed": 0,
            "nodes": [{"id": node, "x_km": 0.0, "y_km": 0.0} for node in ["A", "B", "C", "D"]],
            "edges": [
                edge("A-B", "A", "B", 1.0, 2.0),
                edge("B-D", "B", "D", 1.0, 2.0),
                edge("B-C", "B", "C", 1.0, 5.0),
                edge("C-D", "C", "D", 1.0, 5.0),
            ],
            "stations": [
                {"id": "sA", "node_id": "A", "kind": "test", "available": 1, "target": 0},
                {"id": "sD", "node_id": "D", "kind": "test", "available": 0, "target": 1},
            ],
            "trucks": [{"id": "v1", "start_node_id": "A", "capacity": 10, "initial_load": 0}],
            "events": [{"at_minute": 20.0, "edge_ids": ["B-C"]}],
        }
        routes = [
            {
                "truck_id": "v1",
                "stops": [
                    {"station_id": "sA", "pickup": 1, "drop": 0, "edge_ids": []},
                    {"station_id": "sD", "pickup": 0, "drop": 1, "edge_ids": ["A-B", "B-D"]},
                ],
            }
        ]
        return case, routes

    def test_run_honors_scheduled_closure_after_completion_and_step_partition_agrees(self):
        case, routes = self.post_completion_closure_case()
        run_sim = make_sim(case, MockGraph(case), RecordingPlanner((routes, 0)))
        stepped_sim = make_sim(case, MockGraph(case), RecordingPlanner((routes, 0)))

        run_final = run_sim.run()
        for minutes in [1.0, 3.0, 10.0, 25.0]:
            stepped_final = stepped_sim.step(minutes)

        self.assertEqual(run_final["status"], "complete")
        self.assertEqual(run_final["minute"], 20.0)
        self.assertEqual(run_final["metrics"]["makespan_minutes"], 4.0)
        self.assertTrue(run_final["metrics"]["deadline_ok"])
        self.assertIn({"type": "road", "source": "scheduled", "kind": "close", "edge_ids": ["B-C"], "factor": 1.0, "minute": 20.0}, run_final["trace"])
        for key in ["minute", "status", "trace", "metrics", "inventory", "vehicles", "routes"]:
            self.assertEqual(without_latency(stepped_final[key]), without_latency(run_final[key]), key)

    def simultaneous_case(self):
        case = {
            "version": 2,
            "id": "simultaneous",
            "difficulty": "test",
            "period": "daytime",
            "deadline_minutes": 20.0,
            "seed": 0,
            "nodes": [{"id": node, "x_km": 0.0, "y_km": 0.0} for node in ["a", "b", "c", "x", "y", "z", "u", "v"]],
            "edges": [
                edge("a-b", "a", "b", 1.0, 2.0),
                edge("b-c", "b", "c", 1.0, 3.0),
                edge("x-y", "x", "y", 1.0, 2.0),
                edge("y-z", "y", "z", 1.0, 4.0),
                edge("u-v", "u", "v", 1.0, 1.0),
            ],
            "stations": [
                {"id": "sc", "node_id": "c", "kind": "test", "available": 0, "target": 0},
                {"id": "sz", "node_id": "z", "kind": "test", "available": 0, "target": 0},
            ],
            "trucks": [
                {"id": "v9", "start_node_id": "x", "capacity": 10, "initial_load": 0},
                {"id": "v1", "start_node_id": "a", "capacity": 10, "initial_load": 0},
            ],
            "events": [{"at_minute": 2.0, "edge_ids": ["u-v"]}],
        }
        routes = [
            {"truck_id": "v1", "stops": [{"station_id": "sc", "pickup": 0, "drop": 0, "edge_ids": ["a-b", "b-c"]}]},
            {"truck_id": "v9", "stops": [{"station_id": "sz", "pickup": 0, "drop": 0, "edge_ids": ["x-y", "y-z"]}]},
        ]
        graph = MockGraph(case)
        planner = RecordingPlanner((routes, 0))
        return make_sim(case, graph, planner)

    def test_simultaneous_road_events_exits_and_entries_are_deterministic(self):
        sim = self.simultaneous_case()
        snapshot = sim.step(2.0)
        at_two = [record for record in snapshot["trace"] if record["minute"] == 2.0]
        self.assertEqual([record["type"] for record in at_two], ["road", "exit", "exit", "enter", "enter"])
        self.assertEqual([record["truck_id"] for record in at_two if record["type"] == "exit"], ["v1", "v9"])
        self.assertEqual([record["truck_id"] for record in at_two if record["type"] == "enter"], ["v1", "v9"])
        self.assertEqual(snapshot["incidents"][0]["mode"], "none")

    def test_parallel_trucks_finish_independently_at_fleet_makespan(self):
        sim = self.simultaneous_case()
        final = sim.run()
        self.assertEqual(final["status"], "complete")
        self.assertEqual(final["minute"], 6.0)
        self.assertEqual(final["metrics"]["makespan_minutes"], 6.0)
        self.assertEqual(final["metrics"]["distance_km"], 4.0)
        self.assertEqual([vehicle["edge_id"] for vehicle in final["vehicles"]], [None, None])

    def zero_service_case(self):
        return {
            "version": 2,
            "id": "zero-service",
            "difficulty": "test",
            "period": "daytime",
            "deadline_minutes": 5.0,
            "seed": 0,
            "nodes": [{"id": "A", "x_km": 0.0, "y_km": 0.0}],
            "edges": [],
            "stations": [{"id": "sA", "node_id": "A", "kind": "test", "available": 0, "target": 2}],
            "trucks": [{"id": "v1", "start_node_id": "A", "capacity": 10, "initial_load": 2}],
            "events": [],
        }

    def test_zero_duration_service_at_anchor_is_immediate_and_traced_once(self):
        case = self.zero_service_case()
        routes = [{"truck_id": "v1", "stops": [{"station_id": "sA", "pickup": 0, "drop": 2, "edge_ids": []}]}]
        sim = make_sim(case, MockGraph(case), RecordingPlanner((routes, 0)))
        snapshot = sim.step(0.0)
        self.assertEqual(snapshot["status"], "complete")
        self.assertEqual(snapshot["minute"], 0.0)
        services = [record for record in snapshot["trace"] if record["type"] == "service"]
        self.assertEqual(len(services), 1)
        self.assertEqual(services[0]["minute"], 0.0)
        self.assertEqual(snapshot["inventory"]["sA"], 2)
        self.assertEqual(snapshot["metrics"]["makespan_minutes"], 0.0)

    def fallback_planner(self, initial_routes):
        def respond(case, graph, inventory, vehicles, call_number):
            if call_number == 1:
                return copy.deepcopy(initial_routes), 0
            anchor = vehicles["v1"]["node"]
            path = graph.path(anchor, "D", case["period"], weight="time")
            if path is None:
                return [], 6
            return [
                {
                    "truck_id": "v1",
                    "stops": [{"station_id": "sD", "pickup": 0, "drop": 6, "edge_ids": list(path["edge_ids"])}],
                }
            ], 0

        return RecordingPlanner(respond)

    def test_unreachable_stall_reopens_and_finish_without_duplicate_service(self):
        events = [{"at_minute": 1.0, "edge_ids": ["B-D", "B-C", "C-D"]}]
        case = worked_case(events=events)
        graph = MockGraph(case)
        planner = self.fallback_planner(initial_worked_routes())
        sim = make_sim(case, graph, planner)

        stalled = sim.run()
        self.assertEqual(stalled["status"], "incomplete")
        self.assertEqual(stalled["minute"], 10.0)
        self.assertEqual(stalled["metrics"]["remaining"], 6)
        vehicle = stalled["vehicles"][0]
        self.assertEqual(vehicle["node"], "B")
        self.assertIsNone(vehicle["edge_id"])
        self.assertEqual(vehicle["load"], 6)
        self.assertEqual(len(planner.calls), 2)
        self.assertEqual(planner.calls[0]["closed"], set())
        self.assertEqual(planner.calls[1]["closed"], {"B-D", "B-C", "C-D"})
        self.assertEqual(planner.calls[1]["vehicles"]["v1"], {"node": "B", "load": 6, "ready": 10.0})
        self.assertEqual(stalled["incidents"][0]["mode"], "global")
        self.assertEqual(stalled["incidents"][0]["new_routes"], [])

        reopened = sim.event("open", ["B-C", "C-D"])
        open_records = [record for record in reopened["trace"] if record["type"] == "road" and record["kind"] == "open"]
        self.assertEqual(open_records[-1].get("source"), "manual")
        self.assertEqual(reopened["vehicles"][0]["edge_id"], "B-C")
        self.assertEqual(reopened["vehicles"][0]["eta"], 14.0)
        final = sim.run()
        self.assertEqual(final["status"], "complete")
        self.assertEqual(final["minute"], 18.0)
        services = [record for record in final["trace"] if record["type"] == "service"]
        self.assertEqual(len(services), 1)
        self.assertEqual(services[0]["drop"], 6)
        self.assertEqual(final["inventory"]["sD"], 6)

    def simple_late_case(self):
        return {
            "version": 2,
            "id": "late",
            "difficulty": "test",
            "period": "daytime",
            "deadline_minutes": 5.0,
            "seed": 0,
            "nodes": [{"id": "A", "x_km": 0.0, "y_km": 0.0}, {"id": "D", "x_km": 1.0, "y_km": 0.0}],
            "edges": [edge("A-D", "A", "D", 2.0, 10.0)],
            "stations": [{"id": "sD", "node_id": "D", "kind": "test", "available": 0, "target": 6}],
            "trucks": [{"id": "v1", "start_node_id": "A", "capacity": 10, "initial_load": 6}],
            "events": [],
        }

    def test_committed_post_deadline_exit_flags_lateness_immediately(self):
        case = self.simple_late_case()
        routes = [{"truck_id": "v1", "stops": [{"station_id": "sD", "pickup": 0, "drop": 6, "edge_ids": ["A-D"]}]}]
        sim = make_sim(case, MockGraph(case), RecordingPlanner((routes, 0)))
        snapshot = sim.step(1.0)
        self.assertEqual(snapshot["minute"], 1.0)
        self.assertEqual(snapshot["metrics"]["makespan_minutes"], 10.0)
        self.assertFalse(snapshot["metrics"]["deadline_ok"])
        self.assertEqual(snapshot["status"], "running")

    def test_late_but_reachable_case_continues_to_finish(self):
        case = self.simple_late_case()
        routes = [{"truck_id": "v1", "stops": [{"station_id": "sD", "pickup": 0, "drop": 6, "edge_ids": ["A-D"]}]}]
        sim = make_sim(case, MockGraph(case), RecordingPlanner((routes, 0)))
        final = sim.run()
        self.assertEqual(final["status"], "late")
        self.assertEqual(final["minute"], 10.0)
        self.assertFalse(final["metrics"]["deadline_ok"])
        self.assertEqual(final["metrics"]["remaining"], 0)
        self.assertEqual(final["inventory"]["sD"], 6)
        self.assertEqual(len([record for record in final["trace"] if record["type"] == "service"]), 1)

    def traffic_case(self):
        return {
            "version": 2,
            "id": "traffic",
            "difficulty": "test",
            "period": "daytime",
            "deadline_minutes": 200.0,
            "seed": 0,
            "nodes": [{"id": node, "x_km": 0.0, "y_km": 0.0} for node in ["A", "B", "C"]],
            "edges": [edge("A-B", "A", "B", 2.0, 10.0), edge("B-C", "B", "C", 1.0, 5.0)],
            "stations": [{"id": "sC", "node_id": "C", "kind": "test", "available": 0, "target": 0}],
            "trucks": [{"id": "v1", "start_node_id": "A", "capacity": 10, "initial_load": 0}],
            "events": [],
        }

    def test_traffic_factor_is_absolute_and_inflight_entry_price_is_locked(self):
        case = self.traffic_case()
        routes = [{"truck_id": "v1", "stops": [{"station_id": "sC", "pickup": 0, "drop": 0, "edge_ids": ["A-B", "B-C"]}]}]
        sim = make_sim(case, MockGraph(case), RecordingPlanner((routes, 0)))
        sim.step(1.0)
        snapshot = sim.event("traffic", ["A-B", "B-C"], factor=10.0)
        self.assertEqual(snapshot["traffic"], {"A-B": 10.0, "B-C": 10.0})
        self.assertEqual(snapshot["incidents"][0]["mode"], "local")
        final = sim.run()
        exits = {record["edge_id"]: record["minute"] for record in final["trace"] if record["type"] == "exit"}
        self.assertEqual(exits["A-B"], 10.0)
        self.assertEqual(exits["B-C"], 60.0)
        self.assertEqual(final["minute"], 60.0)
        self.assertEqual(final["status"], "complete")

    def test_late_local_repair_falls_back_to_global_allocation(self):
        events = [{"at_minute": 5.0, "edge_ids": ["B-D"]}]
        case = worked_case(deadline=16.0, events=events, direct_minutes=5.0, alt_minutes=10.0)
        graph = MockGraph(case)
        planner = self.fallback_planner(initial_worked_routes())
        sim = make_sim(case, graph, planner)
        snapshot = sim.step(5.0)
        self.assertEqual(snapshot["incidents"][0]["mode"], "global")
        self.assertEqual(len(planner.calls), 2)
        self.assertEqual(planner.calls[1]["vehicles"]["v1"]["node"], "B")
        self.assertEqual(planner.calls[1]["vehicles"]["v1"]["ready"], 10.0)
        final = sim.run()
        self.assertEqual(final["status"], "late")
        self.assertEqual(final["minute"], 30.0)
        self.assertFalse(final["metrics"]["deadline_ok"])
        self.assertEqual(final["inventory"]["sD"], 6)

    def test_infeasible_service_is_not_traced_and_becomes_incomplete(self):
        case = self.zero_service_case()
        routes = [{"truck_id": "v1", "stops": [{"station_id": "sA", "pickup": 0, "drop": 3, "edge_ids": []}]}]
        sim = make_sim(case, MockGraph(case), RecordingPlanner((routes, 0)))
        snapshot = sim.step(0.0)
        self.assertEqual(snapshot["status"], "incomplete")
        self.assertEqual([record for record in snapshot["trace"] if record["type"] == "service"], [])
        self.assertEqual(snapshot["inventory"]["sA"], 0)
        self.assertEqual(snapshot["vehicles"][0]["load"], 2)

    def test_fractional_service_quantity_is_infeasible_and_not_traced(self):
        case = self.zero_service_case()
        routes = [{"truck_id": "v1", "stops": [{"station_id": "sA", "pickup": 0, "drop": 1.5, "edge_ids": []}]}]
        sim = make_sim(case, MockGraph(case), RecordingPlanner((routes, 0)))
        snapshot = sim.step(0.0)
        self.assertEqual(snapshot["status"], "incomplete")
        self.assertEqual([record for record in snapshot["trace"] if record["type"] == "service"], [])
        self.assertEqual(snapshot["inventory"]["sA"], 0)
        self.assertEqual(snapshot["vehicles"][0]["load"], 2)


if __name__ == "__main__":
    unittest.main()
