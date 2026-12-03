"""Integration checks for the geographic dispatch settings."""
import json
import os
from pathlib import Path
import sys
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(os.environ["BACKEND_ROOT"]).resolve()
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "map-demo"))
from serve import create_server
from benchmarks.validator import validate


class DispatchSettingsTest(unittest.TestCase):
    def setUp(self):
        server = create_server(ROOT, 0)
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.origin = f"http://127.0.0.1:{server.server_port}"

    def api(self, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        with urlopen(Request(self.origin + path, data=data, headers={"Content-Type": "application/json", "Origin": self.origin})) as response:
            return json.load(response)

    def test_expanded_roads_and_real_twelve_van_dispatch(self):
        start = self.api("/api/state")
        case = start["scenario"]
        self.assertEqual(case["id"], "manhattan_downtown")
        self.assertGreater(len(case["edges"]), 544)
        self.assertGreater(len(case["nodes"]), 332)
        reset = {"scenario_id": case["id"], "algorithm": "hill", "period": case["period"]}
        changed = self.api("/api/reset", {**reset, "fleet_size": 12})
        self.assertEqual(len(changed["vehicles"]), 12)
        self.assertEqual(len(set(t["start_node_id"] for t in changed["scenario"]["trucks"])), 12)
        self.assertTrue(all(v["load"] == 0 for v in changed["vehicles"]))
        self.assertTrue(all(t["capacity"] == 10 for t in changed["scenario"]["trucks"]))
        finish = self.api("/api/step", {"minutes": 200})
        result = validate(changed["scenario"], finish["trace"])
        self.assertTrue(result["valid"] and result["complete"] and result["deadline_ok"], result)
        self.assertTrue(any(row["type"] == "service" and int(row["truck_id"][-2:]) > 3 for row in finish["trace"]))
        for wrong in (True, 1, 13, 3.5, None):
            with self.assertRaises(HTTPError) as caught:
                self.api("/api/reset", {**reset, "fleet_size": wrong})
            self.assertEqual(caught.exception.code, 400)
            caught.exception.close()
            self.assertEqual(self.api("/api/state"), finish)
        self.assertEqual(len(self.api("/api/reset", reset)["vehicles"]), 3)

    def test_expanded_point_preview_apply_and_fleet_reset(self):
        point = {"id": "p", "longitude": -74.008, "latitude": 40.717, "available": 3, "target": 3}
        payload = {"scenario_id": "manhattan_downtown", "period": "morning", "algorithm": "hill", "points": [point], "fleet_size": 8}
        snapshot = self.api("/api/state")
        preview = self.api("/api/layout/preview", payload)
        self.assertEqual(len(preview["vehicles"]), 8)
        self.assertEqual(self.api("/api/state"), snapshot)
        applied = self.api("/api/layout", payload)
        self.assertEqual(applied["routes"], preview["routes"])
        restart = self.api("/api/reset", {"scenario_id": "custom_layout", "algorithm": "hill", "fleet_size": 12, "period": "morning"})
        self.assertEqual(len(restart["vehicles"]), 12)
        self.assertEqual(restart["scenario"]["stations"], applied["scenario"]["stations"])
