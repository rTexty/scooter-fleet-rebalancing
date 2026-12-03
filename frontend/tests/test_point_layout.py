"""Road-side point authoring, using small geometry fixtures only in tests."""
import copy
import json
import os
from pathlib import Path
import sys
import threading
import unittest
import urllib.request
import urllib.error

FRONTEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FRONTEND / "map-demo"))
sys.path.insert(0, os.environ["BACKEND_ROOT"])
from point_layout import approach, build_layout, inside, blocked
from build_footprints import extract_buildings


def case_fixture():
    coords = [[-74.009, 40.710], [-74.005, 40.710], [-74.005, 40.714], [-74.009, 40.714]]
    nodes = [dict(id=str(i), longitude=p[0], latitude=p[1], x_km=i, y_km=0) for i, p in enumerate(coords)]
    edges = [dict(id=f"e{i}{j}", **{"from": str(i), "to": str(j)}, name=f"Road {i}-{j}", geometry=[coords[i], coords[j]], distance_km=1, travel_minutes=dict.fromkeys(["morning", "daytime", "evening", "night"], 2)) for i, j in [(0, 1), (1, 0), (1, 2), (2, 3), (3, 0)]]
    return dict(version=2, id="fixture", difficulty="test", period="daytime", deadline_minutes=100, seed=1, nodes=nodes, edges=edges, stations=[], trucks=[dict(id="van", start_node_id="0", capacity=10, initial_load=0)], events=[], geography=dict(bounds=[-74.01, 40.709, -74.004, 40.715]))


BUILDING = dict(id="building", rings=[[[-74.008, 40.711], [-74.006, 40.711], [-74.006, 40.713], [-74.008, 40.713], [-74.008, 40.711]]])


class PointLayoutTest(unittest.TestCase):
    def test_building_uses_nearest_visible_facade(self):
        case = case_fixture()
        point = [-74.007, 40.7111]
        result = approach(case, point, [BUILDING])
        self.assertEqual(result["building_id"], "building")
        self.assertAlmostEqual(result["facade"][1], 40.711)
        self.assertAlmostEqual(result["coordinate"][1], 40.710)
        self.assertFalse(blocked(result["facade"], result["coordinate"], [BUILDING]))
        self.assertTrue(blocked(point, result["coordinate"], [BUILDING]))

    def test_holes_are_not_building_interiors(self):
        hole = [[-74.0075, 40.7115], [-74.0065, 40.7115], [-74.0065, 40.7125], [-74.0075, 40.7125], [-74.0075, 40.7115]]
        self.assertFalse(inside([-74.007, 40.712], [BUILDING["rings"][0], hole]))
        with self.assertRaisesRegex(ValueError, "No unobstructed"):
            approach(case_fixture(), [-74.007, 40.712], [{**BUILDING, "rings": [BUILDING["rings"][0], hole]}])

    def test_one_way_and_shared_stop_preserve_topology(self):
        base = case_fixture()
        base["edges"] = [e for e in base["edges"] if e["id"] != "e10"]
        points = [dict(id="a", longitude=-74.007, latitude=40.710, available=8, target=0), dict(id="b", longitude=-74.007, latitude=40.710, available=0, target=8)]
        case = build_layout(base, points, [], "night")
        self.assertEqual(len(case["nodes"]), 5)
        stop = case["stations"][0]["node_id"]
        self.assertEqual(stop, case["stations"][1]["node_id"])
        self.assertEqual([e["to"] for e in case["edges"] if e["from"] == stop], ["1"])

    def test_extract_joins_multipolygon_outer_and_preserves_hole(self):
        coords = [[0, 0], [4, 0], [4, 4], [0, 4], [1, 1], [2, 1], [2, 2], [1, 2]]
        nodes = ''.join(f'<node id="{i}" lon="{p[0]}" lat="{p[1]}"/>' for i, p in enumerate(coords))
        ways = ''.join(f'<way id="{i}">' + ''.join(f'<nd ref="{n}"/>' for n in refs) + '</way>' for i, refs in [(10, [0, 1, 2]), (11, [0, 3, 2]), (12, [4, 5, 6, 7, 4])])
        xml = f'<osm>{nodes}{ways}<relation id="1"><tag k="type" v="multipolygon"/><tag k="building" v="yes"/><member type="way" ref="10" role="outer"/><member type="way" ref="11" role="outer"/><member type="way" ref="12" role="inner"/></relation></osm>'
        result = extract_buildings(xml.encode())
        self.assertEqual(len(result), 1)
        self.assertEqual(len(result[0]["rings"]), 2)
        self.assertTrue(inside([3, 3], result[0]["rings"]))
        self.assertFalse(inside([1.5, 1.5], result[0]["rings"]))
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            extract_buildings(xml.replace('<member type="way" ref="11" role="outer"/>', '').encode())

    def test_split_both_directions_preserves_cost_and_input(self):
        base = case_fixture()
        before = copy.deepcopy(base)
        points = [dict(id="p1", longitude=-74.007, latitude=40.710, available=8, target=0), dict(id="p2", longitude=-74.006, latitude=40.710, available=0, target=8)]
        case = build_layout(base, points, [], "daytime")
        self.assertEqual(base, before)
        self.assertEqual(len(case["nodes"]), 6)
        for original in base["edges"]:
            parts = [e for e in case["edges"] if e.get("source_edge_id", e["id"]) == original["id"]]
            self.assertAlmostEqual(sum(e["distance_km"] for e in parts), original["distance_km"])
            self.assertAlmostEqual(sum(e["travel_minutes"]["daytime"] for e in parts), 2)
        self.assertEqual({e["from"] for e in case["edges"] if e["to"] == case["stations"][0]["node_id"]}, {"0", case["stations"][1]["node_id"]})
        sys.path.insert(0, os.environ["BACKEND_ROOT"])
        from backend.simulation import Simulation
        from benchmarks.validator import validate
        final = Simulation(case).run()
        result = validate(case, final["trace"])
        self.assertTrue(result["valid"], result["errors"])
        self.assertTrue(result["complete"])
        self.assertEqual(final["inventory"], {"p1": 0, "p2": 8})
        self.assertEqual([r["station_id"] for r in final["trace"] if r["type"] == "service"], ["p1", "p2"])

    def test_validation_and_inventory_balance(self):
        base = case_fixture()
        valid = dict(id="p1", longitude=-74.007, latitude=40.710, available=1, target=1)
        for patch in [dict(available=-1), dict(target=1.5), dict(available=True), dict(available=1001), dict(longitude=float("nan")), dict(latitude=0), dict(id="<script>"), dict(unexpected=1)]:
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                build_layout(base, [{**valid, **patch}], [], "daytime")
        with self.assertRaisesRegex(ValueError, "balance"):
            build_layout(base, [{**valid, "target": 2}], [], "daytime")
        with self.assertRaisesRegex(ValueError, "unique"):
            build_layout(base, [valid, valid], [], "daytime")
        for points in [None, [], [valid] * 51]:
            with self.assertRaises(ValueError):
                build_layout(base, points, [], "daytime")
        with self.assertRaises(ValueError):
            build_layout(base, [valid], [], "not-a-period")

    def test_real_footprints_have_provenance(self):
        data = json.loads((FRONTEND / "map-demo" / "osm-buildings.json").read_text())
        roads = json.loads((FRONTEND / "map-demo" / "osm-roads.json").read_text())
        self.assertEqual(data["source"], roads["source"])
        self.assertGreater(len(data["buildings"]), 500)
        self.assertTrue(all(b["rings"][0][0] == b["rings"][0][-1] for b in data["buildings"]))

    def test_api_uses_real_simulator_and_failed_drafts_preserve_run(self):
        from serve import create_server
        from benchmarks.validator import validate
        with create_server(os.environ["BACKEND_ROOT"], 0) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            origin = f"http://127.0.0.1:{server.server_port}"

            def post(path, body, request_origin=origin):
                req = urllib.request.Request(origin + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "Origin": request_origin})
                with urllib.request.urlopen(req) as response:
                    return json.load(response)

            try:
                post("/api/step", {"minutes": 1})
                before = server.service.state()
                base_id = before["scenario"]["id"]
                p = dict(id="pickup", longitude=-74.00703651111111, latitude=40.71151104444445, available=8, target=0)
                q = dict(id="drop", longitude=-74.0065, latitude=40.714, available=0, target=8)
                payload = dict(scenario_id=base_id, algorithm="hill", period="daytime", points=[p, q])
                for bad in [{**payload, "period": "unknown"}, {**payload, "period": []}, {**payload, "points": [p]}, {**payload, "unexpected": True}]:
                    with self.assertRaises(urllib.error.HTTPError) as error:
                        post("/api/layout", bad)
                    self.assertEqual(error.exception.code, 400)
                    error.exception.close()
                    self.assertEqual(before, server.service.state())
                with self.assertRaises(urllib.error.HTTPError) as error:
                    post("/api/layout", payload, "https://unrelated.example")
                self.assertEqual(error.exception.code, 403)
                error.exception.close()
                access = post("/api/point", dict(scenario_id=base_id, coordinate=[p["longitude"], p["latitude"]]))
                self.assertIsNotNone(access["building_id"])
                preview = post("/api/layout/preview", payload)
                self.assertEqual(preview["minute"], 0)
                self.assertTrue(any(r["stops"] for r in preview["routes"]))
                self.assertEqual(before, server.service.state())
                self.assertNotIn("custom_layout", server.service.scenarios)
                initial = post("/api/layout", payload)
                self.assertEqual(preview["routes"], initial["routes"])
                self.assertEqual(initial["minute"], 0)
                self.assertEqual(initial["scenario"]["layout_base"], base_id)
                final = post("/api/step", dict(minutes=100))
                result = validate(initial["scenario"], final["trace"])
                self.assertTrue(result["valid"], result["errors"])
                self.assertTrue(result["complete"])
                self.assertEqual(final["inventory"], {"pickup": 0, "drop": 8})
                reset = post("/api/reset", dict(scenario_id="custom_layout", algorithm="greedy", period="night"))
                self.assertEqual(reset["scenario"]["stations"][0]["target"], 0)
                self.assertEqual(reset["scenario"]["stations"][1]["target"], 8)
                comparison = post("/api/benchmark", dict(scenario_ids=["custom_layout"], algorithms=["greedy"], seeds=[1]))
                self.assertEqual(len(comparison["results"]), 1)
            finally:
                server.shutdown()
                thread.join(timeout=3)


if __name__ == "__main__":
    unittest.main()
