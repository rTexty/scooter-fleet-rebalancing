"""Regression and adversarial tests for the independent v2 trace validator."""

from __future__ import annotations

import copy
import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from benchmarks.validator import validate


ROOT = Path(__file__).resolve().parents[1]
EPS = 1e-7


def travel(minutes):
    return {
        "morning": float(minutes),
        "daytime": float(minutes),
        "evening": float(minutes),
        "night": float(minutes),
    }


def worked_case(deadline=30.0, events=None):
    if events is None:
        events = [{"at_minute": 3.0, "edge_ids": ["bd"]}]
    return {
        "version": 2,
        "id": "validator-worked-example",
        "difficulty": "test",
        "period": "daytime",
        "deadline_minutes": float(deadline),
        "seed": 7,
        "nodes": [{"id": node} for node in ("A", "B", "C", "D")],
        "edges": [
            {"id": "ab", "from": "A", "to": "B", "distance_km": 2.0, "travel_minutes": travel(4.0)},
            {"id": "bd", "from": "B", "to": "D", "distance_km": 5.0, "travel_minutes": travel(10.0)},
            {"id": "bc", "from": "B", "to": "C", "distance_km": 3.0, "travel_minutes": travel(6.0)},
            {"id": "cd", "from": "C", "to": "D", "distance_km": 3.0, "travel_minutes": travel(6.0)},
        ],
        "stations": [
            {"id": "sa", "node_id": "A", "kind": "residential", "available": 6, "target": 0},
            {"id": "sd", "node_id": "D", "kind": "transit", "available": 0, "target": 6},
        ],
        "trucks": [
            {"id": "v1", "start_node_id": "A", "capacity": 10, "initial_load": 0},
        ],
        "events": copy.deepcopy(events),
    }


def worked_trace():
    return [
        {"type": "service", "truck_id": "v1", "station_id": "sa", "pickup": 6, "drop": 0, "minute": 0.0, "id": "svc-pickup"},
        {"type": "enter", "truck_id": "v1", "edge_id": "ab", "minute": 0.0},
        {"type": "road", "kind": "close", "edge_ids": ["bd"], "factor": 1.0, "minute": 3.0},
        {"type": "exit", "truck_id": "v1", "edge_id": "ab", "minute": 4.0},
        {"type": "enter", "truck_id": "v1", "edge_id": "bc", "minute": 4.0},
        {"type": "exit", "truck_id": "v1", "edge_id": "bc", "minute": 10.0},
        {"type": "enter", "truck_id": "v1", "edge_id": "cd", "minute": 10.0},
        {"type": "exit", "truck_id": "v1", "edge_id": "cd", "minute": 16.0},
        {"type": "service", "truck_id": "v1", "station_id": "sd", "pickup": 0, "drop": 6, "minute": 16.0, "id": "svc-drop"},
    ]


def messages(result):
    return "\n".join(result["errors"])


class WorkedExampleTests(unittest.TestCase):
    def test_worked_example_replays_to_completion(self):
        result = validate(worked_case(), worked_trace())
        self.assertEqual([], result["errors"])
        self.assertTrue(result["valid"])
        self.assertTrue(result["complete"])
        self.assertTrue(result["deadline_ok"])
        self.assertAlmostEqual(8.0, result["distance_km"])
        self.assertAlmostEqual(16.0, result["makespan_minutes"])
        self.assertEqual(0, result["remaining"])
        self.assertEqual({"sa": 0, "sd": 6}, result["inventory"])
        self.assertEqual({"v1": 0}, result["loads"])

    def test_late_completion_is_not_illegal_or_incomplete(self):
        result = validate(worked_case(deadline=10.0), worked_trace())
        self.assertTrue(result["valid"], messages(result))
        self.assertTrue(result["complete"])
        self.assertFalse(result["deadline_ok"])

    def test_legal_trace_can_be_incomplete(self):
        case = worked_case(events=[])
        result = validate(case, [])
        self.assertTrue(result["valid"], messages(result))
        self.assertFalse(result["complete"])
        self.assertTrue(result["deadline_ok"])
        self.assertEqual(6, result["remaining"])
        self.assertEqual({"sa": 6, "sd": 0}, result["inventory"])
        self.assertEqual({"v1": 0}, result["loads"])

    def test_traffic_after_entry_does_not_reprice_inflight_edge(self):
        trace = worked_trace()
        trace.insert(2, {"type": "road", "kind": "traffic", "edge_ids": ["ab"], "factor": 2.0, "minute": 1.0})
        result = validate(worked_case(), trace)
        self.assertTrue(result["valid"], messages(result))
        self.assertAlmostEqual(16.0, result["makespan_minutes"])

    def test_traffic_before_entry_is_part_of_locked_entry_price(self):
        trace = [
            {"type": "road", "kind": "traffic", "edge_ids": ["ab"], "factor": 2.0, "minute": 0.0},
            {"type": "service", "truck_id": "v1", "station_id": "sa", "pickup": 6, "drop": 0, "minute": 0.0, "id": "svc-pickup"},
            {"type": "enter", "truck_id": "v1", "edge_id": "ab", "minute": 0.0},
            {"type": "road", "kind": "close", "edge_ids": ["bd"], "factor": 1.0, "minute": 3.0},
            {"type": "exit", "truck_id": "v1", "edge_id": "ab", "minute": 8.0},
        ]
        result = validate(worked_case(), trace)
        self.assertTrue(result["valid"], messages(result))
        self.assertFalse(result["complete"])
        self.assertAlmostEqual(2.0, result["distance_km"])
        self.assertAlmostEqual(8.0, result["makespan_minutes"])


class AdversarialTraceTests(unittest.TestCase):
    def test_skipped_scheduled_closure_is_rejected(self):
        trace = [record for record in worked_trace() if record["type"] != "road"]
        result = validate(worked_case(), trace)
        self.assertFalse(result["valid"])
        self.assertIn("missing scheduled closure", messages(result))

    def test_scheduled_closure_at_wrong_minute_does_not_count(self):
        trace = worked_trace()
        trace[2]["minute"] = 2.0
        result = validate(worked_case(), trace)
        self.assertFalse(result["valid"])
        self.assertIn("missing scheduled closure", messages(result))

    def test_manual_label_does_not_satisfy_scheduled_closure(self):
        trace = worked_trace()
        trace[2]["source"] = "manual"
        result = validate(worked_case(), trace)
        self.assertFalse(result["valid"])
        self.assertIn("missing scheduled closure", messages(result))

    def test_simultaneous_closure_applies_before_entry(self):
        trace = worked_trace()
        trace.insert(4, {"type": "road", "kind": "close", "edge_ids": ["bc"], "factor": 1.0, "minute": 4.0})
        result = validate(worked_case(), trace)
        self.assertFalse(result["valid"])
        self.assertIn("closed edge", messages(result))

    def test_road_event_after_same_minute_entry_is_rejected(self):
        trace = worked_trace()
        road = {"type": "road", "kind": "close", "edge_ids": ["bc"], "factor": 1.0, "minute": 4.0}
        enter_index = next(i for i, record in enumerate(trace) if record["type"] == "enter" and record["edge_id"] == "bc")
        trace.insert(enter_index + 1, road)
        result = validate(worked_case(), trace)
        self.assertFalse(result["valid"])
        self.assertIn("before entries", messages(result))

    def test_missing_exit_is_rejected_and_entry_price_remains_committed(self):
        trace = worked_trace()[:3]
        result = validate(worked_case(), trace)
        self.assertFalse(result["valid"])
        self.assertIn("missing exit", messages(result))
        self.assertFalse(result["complete"])
        self.assertAlmostEqual(2.0, result["distance_km"])
        self.assertAlmostEqual(4.0, result["makespan_minutes"])
        self.assertEqual({"v1": 6}, result["loads"])

    def test_exit_time_must_match_entry_locked_duration(self):
        trace = worked_trace()
        trace[3]["minute"] = 4.01
        result = validate(worked_case(), trace)
        self.assertFalse(result["valid"])
        self.assertIn("expected exit", messages(result))

    def test_exit_without_matching_entry_is_forged(self):
        result = validate(worked_case(events=[]), [{"type": "exit", "truck_id": "v1", "edge_id": "ab", "minute": 4.0}])
        self.assertFalse(result["valid"])
        self.assertIn("without a matching entry", messages(result))

    def test_duplicate_service_ids_are_rejected(self):
        trace = worked_trace()
        trace[-1]["id"] = trace[0]["id"]
        result = validate(worked_case(), trace)
        self.assertFalse(result["valid"])
        self.assertIn("duplicate service id", messages(result))

    def test_wrong_directed_edge_origin_is_rejected(self):
        trace = worked_trace()
        trace[1]["edge_id"] = "bc"
        result = validate(worked_case(), trace)
        self.assertFalse(result["valid"])
        self.assertIn("does not start", messages(result))

    def test_unknown_edge_is_rejected(self):
        trace = worked_trace()
        trace[1]["edge_id"] = "not-a-road"
        result = validate(worked_case(), trace)
        self.assertFalse(result["valid"])
        self.assertIn("unknown edge", messages(result))

    def test_chronological_order_is_enforced(self):
        trace = worked_trace()
        trace[2], trace[3] = trace[3], trace[2]
        result = validate(worked_case(), trace)
        self.assertFalse(result["valid"])
        self.assertIn("chronological", messages(result))

    def test_same_minute_services_use_stable_truck_id_order(self):
        case = worked_case(events=[])
        case["trucks"] = [
            {"id": "v0", "start_node_id": "A", "capacity": 10, "initial_load": 0},
            {"id": "v1", "start_node_id": "A", "capacity": 10, "initial_load": 0},
        ]
        trace = [
            {"type": "service", "truck_id": "v1", "station_id": "sa", "pickup": 1, "drop": 0, "minute": 0.0, "id": "s1"},
            {"type": "service", "truck_id": "v0", "station_id": "sa", "pickup": 1, "drop": 0, "minute": 0.0, "id": "s2"},
        ]
        result = validate(case, trace)
        self.assertFalse(result["valid"])
        self.assertIn("tie order", messages(result))

    def test_invalid_service_quantities_are_rejected(self):
        bad_values = [(-1, 0), (1.5, 0), (True, 0)]
        for pickup, drop in bad_values:
            with self.subTest(pickup=pickup, drop=drop):
                trace = worked_trace()
                trace[0]["pickup"] = pickup
                trace[0]["drop"] = drop
                result = validate(worked_case(), trace)
                self.assertFalse(result["valid"])
                self.assertIn("quantity", messages(result))

    def test_pickup_cannot_exceed_station_inventory_plus_drop(self):
        trace = worked_trace()
        trace[0]["pickup"] = 7
        result = validate(worked_case(), trace)
        self.assertFalse(result["valid"])
        self.assertIn("insufficient station inventory", messages(result))

    def test_drop_cannot_exceed_truck_load(self):
        trace = worked_trace()
        trace[-1]["drop"] = 7
        result = validate(worked_case(), trace)
        self.assertFalse(result["valid"])
        self.assertIn("insufficient truck load", messages(result))

    def test_capacity_ten_is_enforced(self):
        case = worked_case()
        case["stations"][0]["available"] = 11
        case["stations"][1]["target"] = 11
        trace = worked_trace()
        trace[0]["pickup"] = 11
        trace[-1]["drop"] = 11
        result = validate(case, trace)
        self.assertFalse(result["valid"])
        self.assertIn("capacity", messages(result))


    def test_closure_of_inflight_edge_does_not_cancel_committed_traversal(self):
        case = worked_case(events=[{"at_minute": 1.0, "edge_ids": ["ab"]}])
        trace = [
            {"type": "service", "truck_id": "v1", "station_id": "sa", "pickup": 6, "drop": 0, "minute": 0.0, "id": "svc-pickup"},
            {"type": "enter", "truck_id": "v1", "edge_id": "ab", "minute": 0.0},
            {"type": "road", "kind": "close", "edge_ids": ["ab"], "factor": 1.0, "minute": 1.0},
            {"type": "exit", "truck_id": "v1", "edge_id": "ab", "minute": 4.0},
        ]
        result = validate(case, trace)
        self.assertTrue(result["valid"], messages(result))
        self.assertAlmostEqual(2.0, result["distance_km"])
        self.assertAlmostEqual(4.0, result["makespan_minutes"])

    def test_reopened_edge_can_be_entered_after_manual_open(self):
        trace = worked_trace()
        enter_index = next(i for i, record in enumerate(trace) if record["type"] == "enter" and record["edge_id"] == "bc")
        trace[enter_index]["minute"] = 5.0
        trace[enter_index + 1]["minute"] = 11.0
        trace[enter_index + 2]["minute"] = 11.0
        trace[enter_index + 3]["minute"] = 17.0
        trace[enter_index + 4]["minute"] = 17.0
        trace.insert(enter_index, {"type": "road", "kind": "close", "edge_ids": ["bc"], "factor": 1.0, "minute": 4.0})
        trace.insert(enter_index + 1, {"type": "road", "kind": "open", "edge_ids": ["bc"], "factor": 1.0, "minute": 5.0})
        result = validate(worked_case(), trace)
        self.assertTrue(result["valid"], messages(result))
        self.assertTrue(result["complete"])
        self.assertAlmostEqual(17.0, result["makespan_minutes"])


    def test_manual_preclose_does_not_make_scheduled_closure_record_illegal(self):
        case = worked_case(events=[{"at_minute": 4.0, "edge_ids": ["bc"]}])
        trace = [
            {"type": "service", "truck_id": "v1", "station_id": "sa", "pickup": 6, "drop": 0, "minute": 0.0, "id": "svc-pickup"},
            {"type": "enter", "truck_id": "v1", "edge_id": "ab", "minute": 0.0},
            {"type": "road", "kind": "close", "edge_ids": ["bc"], "factor": 1.0, "minute": 2.0, "source": "manual"},
            {"type": "exit", "truck_id": "v1", "edge_id": "ab", "minute": 4.0},
            {"type": "road", "kind": "close", "edge_ids": ["bc"], "factor": 1.0, "minute": 4.0},
        ]
        result = validate(case, trace)
        self.assertTrue(result["valid"], messages(result))
        self.assertFalse(result["complete"])

    def test_opening_an_already_open_edge_is_a_legal_no_op_manual_event(self):
        trace = worked_trace()
        trace.insert(0, {"type": "road", "kind": "open", "edge_ids": ["bc"], "factor": 1.0, "minute": 0.0, "source": "manual"})
        result = validate(worked_case(), trace)
        self.assertTrue(result["valid"], messages(result))
        self.assertTrue(result["complete"])


    def test_zero_duration_edges_can_chain_at_the_same_minute(self):
        case = worked_case()
        case["edges"][0]["travel_minutes"] = travel(0.0)
        trace = [
            {"type": "service", "truck_id": "v1", "station_id": "sa", "pickup": 6, "drop": 0, "minute": 0.0, "id": "svc-pickup"},
            {"type": "enter", "truck_id": "v1", "edge_id": "ab", "minute": 0.0},
            {"type": "exit", "truck_id": "v1", "edge_id": "ab", "minute": 0.0},
            {"type": "enter", "truck_id": "v1", "edge_id": "bc", "minute": 0.0},
            {"type": "road", "kind": "close", "edge_ids": ["bd"], "factor": 1.0, "minute": 3.0},
            {"type": "exit", "truck_id": "v1", "edge_id": "bc", "minute": 6.0},
            {"type": "enter", "truck_id": "v1", "edge_id": "cd", "minute": 6.0},
            {"type": "exit", "truck_id": "v1", "edge_id": "cd", "minute": 12.0},
            {"type": "service", "truck_id": "v1", "station_id": "sd", "pickup": 0, "drop": 6, "minute": 12.0, "id": "svc-drop"},
        ]
        result = validate(case, trace)
        self.assertTrue(result["valid"], messages(result))
        self.assertTrue(result["complete"])
        self.assertAlmostEqual(12.0, result["makespan_minutes"])

    def test_same_minute_services_in_stable_truck_order_are_legal(self):
        case = worked_case(events=[])
        case["trucks"] = [
            {"id": "v0", "start_node_id": "A", "capacity": 10, "initial_load": 0},
            {"id": "v1", "start_node_id": "A", "capacity": 10, "initial_load": 0},
        ]
        trace = [
            {"type": "service", "truck_id": "v0", "station_id": "sa", "pickup": 1, "drop": 0, "minute": 0.0, "id": "s0"},
            {"type": "service", "truck_id": "v1", "station_id": "sa", "pickup": 1, "drop": 0, "minute": 0.0, "id": "s1"},
        ]
        result = validate(case, trace)
        self.assertTrue(result["valid"], messages(result))
        self.assertEqual({"v0": 1, "v1": 1}, result["loads"])
        self.assertEqual({"sa": 4, "sd": 0}, result["inventory"])

    def test_multi_edge_scheduled_closure_may_be_reconciled_across_records(self):
        case = worked_case(events=[{"at_minute": 3.0, "edge_ids": ["ad", "bd"]}])
        case["edges"].append({"id": "ad", "from": "A", "to": "D", "distance_km": 9.0, "travel_minutes": travel(18.0)})
        trace = worked_trace()
        trace[2]["edge_ids"] = ["bd"]
        trace.insert(3, {"type": "road", "kind": "close", "edge_ids": ["ad"], "factor": 1.0, "minute": 3.0})
        result = validate(case, trace)
        self.assertTrue(result["valid"], messages(result))

    def test_duplicate_scheduled_closure_records_are_rejected(self):
        trace = worked_trace()
        trace.insert(3, dict(trace[2]))
        result = validate(worked_case(), trace)
        self.assertFalse(result["valid"])
        self.assertIn("duplicate scheduled closure", messages(result))


    def test_edge_control_style_case_and_close_without_factor_are_accepted(self):
        case = {
            "version": 2,
            "id": "edge-like",
            "difficulty": "edge",
            "period": "morning",
            "deadline_minutes": 180,
            "nodes": [{"id": "A"}, {"id": "X"}, {"id": "D"}],
            "edges": [
                {"id": "A_X", "from": "A", "to": "X", "distance_km": 1, "travel_minutes": travel(2)},
                {"id": "X_D", "from": "X", "to": "D", "distance_km": 1, "travel_minutes": travel(2)},
            ],
            "stations": [
                {"id": "a", "node_id": "A", "available": 6, "target": 0},
                {"id": "d", "node_id": "D", "available": 0, "target": 6},
            ],
            "trucks": [{"id": "v0", "start_node_id": "A", "capacity": 10, "initial_load": 0}],
            "events": [{"at_minute": 3, "edge_ids": ["X_D"]}],
        }
        trace = [
            {"type": "service", "truck_id": "v0", "station_id": "a", "pickup": 6, "drop": 0, "minute": 0, "id": "s0"},
            {"type": "enter", "truck_id": "v0", "edge_id": "A_X", "minute": 0},
            {"type": "exit", "truck_id": "v0", "edge_id": "A_X", "minute": 2},
            {"type": "enter", "truck_id": "v0", "edge_id": "X_D", "minute": 2},
            {"type": "road", "kind": "close", "edge_ids": ["X_D"], "minute": 3},
            {"type": "exit", "truck_id": "v0", "edge_id": "X_D", "minute": 4},
            {"type": "service", "truck_id": "v0", "station_id": "d", "pickup": 0, "drop": 6, "minute": 4, "id": "s1"},
        ]
        result = validate(case, trace)
        self.assertTrue(result["valid"], messages(result))
        self.assertTrue(result["complete"])
        self.assertAlmostEqual(2.0, result["distance_km"])
        self.assertAlmostEqual(4.0, result["makespan_minutes"])

    def test_traffic_factor_is_absolute_not_multiplicative(self):
        trace = [
            {"type": "road", "kind": "traffic", "edge_ids": ["ab"], "factor": 2.0, "minute": 0.0},
            {"type": "road", "kind": "traffic", "edge_ids": ["ab"], "factor": 1.5, "minute": 0.0},
            {"type": "service", "truck_id": "v1", "station_id": "sa", "pickup": 6, "drop": 0, "minute": 0.0, "id": "svc-pickup"},
            {"type": "enter", "truck_id": "v1", "edge_id": "ab", "minute": 0.0},
            {"type": "road", "kind": "close", "edge_ids": ["bd"], "factor": 1.0, "minute": 3.0},
            {"type": "exit", "truck_id": "v1", "edge_id": "ab", "minute": 6.0},
        ]
        result = validate(worked_case(), trace)
        self.assertTrue(result["valid"], messages(result))
        self.assertAlmostEqual(6.0, result["makespan_minutes"])


    def test_scheduled_closure_may_recur_after_manual_reopen(self):
        case = worked_case(events=[
            {"at_minute": 2.0, "edge_ids": ["bc"]},
            {"at_minute": 5.0, "edge_ids": ["bc"]},
        ])
        trace = [
            {"type": "service", "truck_id": "v1", "station_id": "sa", "pickup": 6, "drop": 0, "minute": 0.0, "id": "svc-pickup"},
            {"type": "enter", "truck_id": "v1", "edge_id": "ab", "minute": 0.0},
            {"type": "road", "kind": "close", "edge_ids": ["bc"], "factor": 1.0, "minute": 2.0},
            {"type": "exit", "truck_id": "v1", "edge_id": "ab", "minute": 4.0},
            {"type": "road", "kind": "open", "edge_ids": ["bc"], "factor": 1.0, "minute": 4.0, "source": "manual"},
            {"type": "road", "kind": "close", "edge_ids": ["bc"], "factor": 1.0, "minute": 5.0},
        ]
        result = validate(case, trace)
        self.assertTrue(result["valid"], messages(result))


    def test_extreme_factor_cannot_create_nonfinite_locked_travel_time(self):
        trace = [
            {"type": "road", "kind": "traffic", "edge_ids": ["ab"], "factor": 1e308, "minute": 0.0},
            {"type": "service", "truck_id": "v1", "station_id": "sa", "pickup": 6, "drop": 0, "minute": 0.0, "id": "svc-pickup"},
            {"type": "enter", "truck_id": "v1", "edge_id": "ab", "minute": 0.0},
        ]
        result = validate(worked_case(events=[]), trace)
        self.assertFalse(result["valid"])
        self.assertIn("finite", messages(result))
        self.assertTrue(math.isfinite(result["makespan_minutes"]))


    def test_overlapping_entry_before_exit_is_forged(self):
        trace = worked_trace()
        trace.insert(2, {"type": "enter", "truck_id": "v1", "edge_id": "bc", "minute": 2.0})
        result = validate(worked_case(), trace)
        self.assertFalse(result["valid"])
        self.assertIn("before exiting", messages(result))

    def test_service_at_wrong_location_is_forged(self):
        trace = worked_trace()
        trace[0]["station_id"] = "sd"
        result = validate(worked_case(), trace)
        self.assertFalse(result["valid"])
        self.assertIn("current node", messages(result))

    def test_negative_minute_is_rejected(self):
        trace = worked_trace()
        trace[0]["minute"] = -0.1
        result = validate(worked_case(), trace)
        self.assertFalse(result["valid"])
        self.assertIn("nonnegative finite", messages(result))


    def test_parallel_trucks_keep_independent_entry_locked_times(self):
        case = worked_case(events=[])
        case["trucks"] = [
            {"id": "v0", "start_node_id": "A", "capacity": 10, "initial_load": 0},
            {"id": "v1", "start_node_id": "A", "capacity": 10, "initial_load": 0},
        ]
        trace = [
            {"type": "enter", "truck_id": "v0", "edge_id": "ab", "minute": 0.0},
            {"type": "road", "kind": "traffic", "edge_ids": ["ab"], "factor": 2.0, "minute": 1.0},
            {"type": "enter", "truck_id": "v1", "edge_id": "ab", "minute": 2.0},
            {"type": "exit", "truck_id": "v0", "edge_id": "ab", "minute": 4.0},
            {"type": "exit", "truck_id": "v1", "edge_id": "ab", "minute": 10.0},
        ]
        result = validate(case, trace)
        self.assertTrue(result["valid"], messages(result))
        self.assertAlmostEqual(4.0, result["distance_km"])
        self.assertAlmostEqual(10.0, result["makespan_minutes"])

    def test_malformed_record_type_values_are_rejected_without_crashing(self):
        trace = [
            {"type": ["enter"], "truck_id": "v1", "edge_id": "ab", "minute": 0.0},
            {"type": "road", "kind": {"close": True}, "edge_ids": ["ab"], "factor": 1.0, "minute": 0.0},
        ]
        result = validate(worked_case(events=[]), trace)
        self.assertFalse(result["valid"])
        self.assertIn("record type", messages(result))

    def test_malformed_case_endpoint_types_are_rejected_without_crashing(self):
        case = worked_case(events=[])
        case["edges"][0]["from"] = ["A"]
        case["trucks"][0]["capacity"] = "10"
        result = validate(case, [])
        self.assertFalse(result["valid"])
        self.assertIn("case:", messages(result))
        self.assertEqual({"v1": 0}, result["loads"])


    def test_boolean_or_float_capacity_fields_are_rejected_in_case(self):
        case = worked_case(events=[])
        case["trucks"][0]["capacity"] = 10.0
        case["trucks"][0]["initial_load"] = False
        result = validate(case, [])
        self.assertFalse(result["valid"])
        self.assertIn("capacity", messages(result))
        self.assertIn("initial_load", messages(result))

    def test_duplicate_case_ids_are_rejected(self):
        case = worked_case(events=[])
        case["nodes"].append({"id": "A"})
        result = validate(case, [])
        self.assertFalse(result["valid"])
        self.assertIn("duplicate node id", messages(result))

    def test_invalid_traffic_factor_is_rejected(self):
        trace = worked_trace()
        trace.insert(2, {"type": "road", "kind": "traffic", "edge_ids": ["ab"], "factor": 0.0, "minute": 1.0})
        result = validate(worked_case(), trace)
        self.assertFalse(result["valid"])
        self.assertIn("factor", messages(result))


class SchemaAndStandaloneTests(unittest.TestCase):
    def test_schema_files_are_json_objects(self):
        schema_dir = ROOT / "benchmarks" / "schemas"
        for name in ("input.schema.json", "validator-output.schema.json", "output.schema.json"):
            with self.subTest(name=name):
                schema_path = schema_dir / name
                self.assertTrue(schema_path.is_file(), f"missing {schema_path}")
                schema = json.loads(schema_path.read_text(encoding="utf-8"))
                self.assertEqual("object", schema.get("type"))
                self.assertIn("$schema", schema)
        output_schema = json.loads((schema_dir / "output.schema.json").read_text(encoding="utf-8"))
        self.assertNotIn('"$ref"', json.dumps(output_schema), "full output schema should be self-contained")

    def test_input_schema_accepts_edge_control_metadata_omissions(self):
        schema = json.loads((ROOT / "benchmarks" / "schemas" / "input.schema.json").read_text(encoding="utf-8"))
        self.assertNotIn("seed", schema["required"], "external edge-control fixtures omit seed")
        station_required = schema["properties"]["stations"]["items"]["required"]
        self.assertNotIn("kind", station_required, "external edge-control fixtures omit station kind")


    def test_standalone_cli_validates_raw_trace_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            case_path = root / "case.json"
            trace_path = root / "trace.json"
            case_path.write_text(json.dumps(worked_case()), encoding="utf-8")
            trace_path.write_text(json.dumps(worked_trace()), encoding="utf-8")
            completed = subprocess.run(
                [sys.executable, "-m", "benchmarks.validator", str(case_path), str(trace_path), "--compact"],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
        self.assertEqual(0, completed.returncode, completed.stderr)
        payload = json.loads(completed.stdout)
        self.assertTrue(payload["valid"])
        self.assertTrue(payload["complete"])
        self.assertEqual({"sa": 0, "sd": 6}, payload["inventory"])


    def test_standalone_cli_exits_nonzero_for_illegal_trace(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            case_path = root / "case.json"
            trace_path = root / "trace.json"
            case_path.write_text(json.dumps(worked_case()), encoding="utf-8")
            trace_path.write_text(json.dumps([]), encoding="utf-8")
            completed = subprocess.run(
                [sys.executable, "-m", "benchmarks.validator", str(case_path), str(trace_path), "--compact"],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
        self.assertEqual(1, completed.returncode, completed.stderr)
        payload = json.loads(completed.stdout)
        self.assertFalse(payload["valid"])
        self.assertIn("missing scheduled closure", "\n".join(payload["errors"]))

    def test_module_help_documents_standalone_usage(self):
        completed = subprocess.run(
            [sys.executable, "-m", "benchmarks.validator", "--help"],
            cwd=ROOT,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        self.assertEqual(0, completed.returncode, completed.stderr)
        self.assertNotIn("RuntimeWarning", completed.stderr)
        self.assertIn("case", completed.stdout.lower())
        self.assertIn("trace", completed.stdout.lower())


if __name__ == "__main__":
    unittest.main()
