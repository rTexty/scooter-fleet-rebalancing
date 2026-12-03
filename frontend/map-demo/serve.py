"""Run the real Switchyard backend with the geographic map frontend."""
import argparse
import json
import sys
from pathlib import Path


def create_server(backend_root, port=58647):
    root = Path(backend_root).resolve()
    if not (root / "backend" / "server.py").is_file():
        raise ValueError("--backend must point to the integrated Switchyard repository")
    sys.path.insert(0, str(root))
    sys.path.insert(0, str(Path(__file__).parent))
    from backend import server
    from point_layout import approach, build_layout
    data_dir = Path(__file__).parent
    original_buildings = json.loads((data_dir / "osm-buildings.json").read_text())["buildings"]
    downtown_buildings = json.loads((data_dir / "downtown-buildings.json").read_text())["buildings"]

    class MapHandler(server.SwitchyardHandler):
        def _handle_write(self, path):
            if path not in {"/api/point", "/api/layout", "/api/layout/preview"}:
                return super()._handle_write(path)
            self._require_same_origin_write()
            body = self._read_json_body()
            required = {"scenario_id", "coordinate"} if path == "/api/point" else {"scenario_id", "algorithm", "period", "points"}
            server._validate_keys(body, required, {"fleet_size"} if path != "/api/point" else set())
            scenario_id = server._validate_identifier(body["scenario_id"], "scenario_id")
            with self.service._benchmark_lock, self.service._lock:
                base = self.service.scenarios.get(scenario_id)
                if base is None or base.get("layout_base"):
                    raise server.ApiError(400, "Choose an original geographic scenario as the layout base")
                buildings = downtown_buildings if scenario_id == "manhattan_downtown" else original_buildings
                try:
                    if path == "/api/point":
                        payload = approach(base, body["coordinate"], buildings)
                    else:
                        server.validate_reset_body({k: v for k, v in body.items() if k != "points"})
                        prepared = server.prepare_case(base, body["period"])
                        if "fleet_size" in body:
                            prepared = server.resize_geographic_fleet(prepared, body["fleet_size"])
                        case = build_layout(prepared, body["points"], buildings, body["period"])
                        simulation = self.service.simulation_factory(case, algorithm=body["algorithm"], seed=case["seed"])
                        payload = self.service._copy_payload(simulation.snapshot())
                        # Publish only after routing and validation succeed; a rejected draft keeps the run intact.
                        if path == "/api/layout":
                            self.service.scenarios = {**self.service.scenarios, case["id"]: case}
                            self.service._simulation = simulation
                            self.service._current_case = self.service._copy_payload(case)
                except ValueError as exc:
                    raise server.ApiError(400, str(exc)) from exc
            self._send_json(payload)

        def _resolve_static(self, path):
            if path == "/map-demo/sample.html":
                path = "/examples/taxi/index.html"
            elif path in {"/", "/map-demo", "/map-demo/"}:
                path = "/map-demo/index.html"
            return super()._resolve_static(path)

        def send_header(self, keyword, value):
            if keyword.lower() == "content-security-policy":
                value = (
                    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                    "img-src 'self' data: blob: https://tiles.openfreemap.org; "
                    "connect-src 'self' https://tiles.openfreemap.org; worker-src 'self' blob:; "
                    "font-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
                )
            super().send_header(keyword, value)

    frontend = Path(__file__).resolve().parents[1]
    httpd = server.create_server(port=port, frontend_dir=frontend, scenario_dir=frontend / "map-demo" / "scenarios",
                                 entry_document="map-demo/index.html")
    httpd.RequestHandlerClass = MapHandler
    return httpd


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", required=True, type=Path)
    parser.add_argument("--port", type=int, default=58647)
    args = parser.parse_args()
    with create_server(args.backend, args.port) as httpd:
        print(f"Switchyard simulator: http://127.0.0.1:{httpd.server_port}/map-demo/", flush=True)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
