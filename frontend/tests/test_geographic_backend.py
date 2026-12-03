"""Integration checks against the actual, externally located simulation backend."""
import importlib.util
import json
import math
import os
from pathlib import Path
import sys
import threading
import unittest
import urllib.request
import urllib.error

FRONTEND = Path(__file__).resolve().parents[1]
ROOT = Path(os.environ["BACKEND_ROOT"]).resolve()
sys.path.insert(0, str(ROOT))
from backend.catalog import prepare_case
from backend.graph import validate_scenario
from backend.simulation import Simulation
from benchmarks.validator import validate

spec = importlib.util.spec_from_file_location("build_scenarios", FRONTEND / "map-demo" / "build_scenarios.py")
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


class GeographicBackendTest(unittest.TestCase):
    def test_launcher_preserves_same_origin_protection_and_narrow_csp(self):
        launch_spec = importlib.util.spec_from_file_location("map_serve", FRONTEND / "map-demo" / "serve.py")
        launch = importlib.util.module_from_spec(launch_spec)
        launch_spec.loader.exec_module(launch)
        with launch.create_server(ROOT, 0) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            origin = f"http://127.0.0.1:{server.server_port}"
            try:
                with urllib.request.urlopen(origin + "/map-demo/") as response:
                    csp = response.headers["Content-Security-Policy"]
                    self.assertIn("connect-src 'self' https://tiles.openfreemap.org;", csp)
                    self.assertNotIn("*", csp)
                    self.assertIn('id="map-host"', response.read().decode())
                request = urllib.request.Request(origin + "/api/step", data=b'{"minutes":1}', headers={"Content-Type": "application/json", "Origin": "https://unrelated.example"})
                with self.assertRaises(urllib.error.HTTPError) as error:
                    urllib.request.urlopen(request)
                self.assertEqual(error.exception.code, 403)
                error.exception.close()
                with urllib.request.urlopen(origin + "/api/state") as response:
                    self.assertEqual(json.load(response)["minute"], 0)
            finally:
                server.shutdown()
                thread.join(timeout=3)

    def test_graph_uses_osm_nodes_and_respects_one_way(self):
        extract = json.loads((FRONTEND / "map-demo" / "osm-roads.json").read_text())
        nodes, edges = builder.road_graph(extract)
        ways = {way["id"]: way for way in extract["ways"]}
        self.assertEqual(len(nodes), 166)
        self.assertEqual(len(edges), 272)
        self.assertEqual(len(builder.strongly_connected(edges)), len(nodes))
        for edge in edges:
            way = ways[edge["osm_way_id"]]
            geometry = way["geometry"]
            self.assertTrue(all(p in geometry for p in edge["geometry"]))
            self.assertAlmostEqual(edge["distance_km"], sum(builder.distance(a, b) for a, b in zip(edge["geometry"], edge["geometry"][1:])))
            if way["tags"].get("oneway") in {"yes", "1", "true"}:
                self.assertLess(way["nodes"].index(edge["from"]), way["nodes"].index(edge["to"]))
            for point in edge["geometry"]:
                self.assertTrue(builder.BOUNDS[0] <= point[0] <= builder.BOUNDS[2])
                self.assertTrue(builder.BOUNDS[1] <= point[1] <= builder.BOUNDS[3])

    def test_all_scenarios_preserve_demand_and_validate_in_all_periods(self):
        for file in sorted((FRONTEND / "map-demo" / "scenarios").glob("*.json")):
            case = json.loads(file.read_text())
            source = json.loads((ROOT / "benchmarks" / "scenarios" / f"{case['origin']['source_scenario']}.json").read_text())
            self.assertEqual([(s["id"], s["available"], s["target"]) for s in case["stations"]], [(s["id"], s["available"], s["target"]) for s in source["stations"]])
            self.assertEqual(case["target_profiles"], source["target_profiles"])
            self.assertEqual([t["capacity"] for t in case["trucks"]], [t["capacity"] for t in source["trucks"]])
            for period in builder.PERIODS:
                for algorithm in ("greedy", "hill", "anneal"):
                    with self.subTest(case=case["id"], period=period, algorithm=algorithm):
                        prepared = prepare_case(case, period)
                        validate_scenario(prepared)
                        final = Simulation(prepared, algorithm=algorithm).run()
                        result = validate(prepared, final["trace"])
                        self.assertTrue(result["valid"], result["errors"])
                        self.assertTrue(result["complete"])
                        self.assertTrue(result["deadline_ok"])
                        self.assertEqual(result["remaining"], 0)
                        self.assertTrue(math.isclose(final["metrics"]["traveled_km"], result["distance_km"]))

    def test_closure_and_traffic_preserve_entered_edge_load_and_exit_time(self):
        case = json.loads((FRONTEND / "map-demo" / "scenarios" / "manhattan_medium.json").read_text())
        sim = Simulation(case)
        before = sim.step(.25)
        occupied = next(v for v in before["vehicles"] if v["edge_id"] and v["load"])
        for kind in ("close", "traffic", "open"):
            after = sim.event(kind, [occupied["edge_id"]], factor=4)
            current = next(v for v in after["vehicles"] if v["id"] == occupied["id"])
            self.assertEqual(before["inventory"], after["inventory"])
            for field in ("node", "load", "edge_id", "progress", "eta"):
                self.assertEqual(current[field], occupied[field])
        final = sim.run()
        self.assertTrue(validate(case, final["trace"])["valid"])


if __name__ == "__main__":
    unittest.main()
