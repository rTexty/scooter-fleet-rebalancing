# Switchyard frontend

The owner-selected map is now the [live geographic simulator](map-demo/README.md): deck.gl + MapLibre + OpenFreeMap with the actual Python backend. Run `python3 frontend/map-demo/serve.py --backend /path/to/ITAI_hack --port 58647` and open <http://127.0.0.1:58647/map-demo/>. Three geographic variants preserve existing fleet inputs on actual OSM roads. The original taxi sample remains at `map-demo/sample.html`; the earlier offline implementation is documented below.

An offline scooter-fleet command center. Serve this directory at `/` from the local Python service. MapLibre GL JS 6.20.0 is vendored locally under BSD-3-Clause. There is no build step, CDN, font request, analytics call or frontend mock fallback. Opening `index.html` through `file://` does not provide the required API; use the local server.

## Integration

The coordinator-owned `docs/contracts.md` is authoritative. The app uses `GET /api/scenarios`, `GET /api/state` and `POST /api/reset`, `/api/step`, `/api/event`, `/api/benchmark`. Responses are direct JSON. Only a 404 from initial state triggers default reset; other failures surface an error. Reconnect preserves the existing simulation.

Playback serializes one-minute step requests. Speed controls presentation pacing; 1× is approximately one simulation minute per second plus service compute time. Pause also occurs when the document becomes hidden or an edit/comparison begins. No state is updated optimistically. Failed writes block further writes until reconnect confirms server state.

Scenario, strategy and time-slot changes reset the simulation. A directed-road editor can apply closures, reopenings and positive absolute traffic multipliers to one or both supplied directions. Incident shortcuts pick an open remaining-route edge or an actual open graph edge at random. Before/after route details and deltas come from returned incidents. Closing an entered edge never relocates its vehicle in the frontend.

The full-screen MapLibre map uses supplied kilometer coordinates and graph edges as GeoJSON. Blocks are bounded graph faces; no geographic tiles or invented roads are used. Coordinate-free inputs are explicitly rendered as topology. Vehicle animation follows chronological trace junctions; missing trace evidence results in a discrete state update rather than an invented trajectory.

Station names are displayed when present, with IDs retained for identity. Benchmarks group by scenario/seed, keep incomplete/invalid/late outcomes, and export the original JSON. Remaining-route CSV contains projected load and remaining edge IDs; executed-route CSV contains the ordered traversal and service ledger. Snapshot JSON contains the complete service state.

## Operational accounting

- Actual distance uses `metrics.traveled_km`, the service's exact odometer including in-flight progress. Older responses without this field use `distance_km` under an explicit **Committed distance** label. Makespan remains labeled **Committed makespan** because entered roads already contribute their exit time. Projected distance and finish are labeled separately.
- Estimated remaining minutes equal `max(0, planned_makespan_minutes - minute)`; incomplete runs show **Unresolved**, never a misleading zero completion estimate. Vehicle service arrival uses absolute `destination_eta`, with a separate countdown to the destination. `eta` is used only for the occupied edge's next junction; a missing destination ETA stays unavailable.
- Fleet onboard sums actual vehicle loads. Active vans count vehicles currently on an edge; assigned but stationary vans remain **Ready** in the dispatch list. Current traffic shows the range of actual directed-road multipliers. Latest event latency comes from the last returned incident, not solver timing or a frontend timer.
- The executed sheet and CSV pair enter/exit records for the selected vehicle, preserve repeated edges and instantaneous service order, and calculate duration from recorded timestamps. A traversal without an exit stays **In progress** with no invented completion time. Road length comes from its scenario edge; current traffic never rewrites historical duration. Loads start from the scenario's initial load and change only at recorded service.
- Station symbols distinguish shortage, surplus and exact balance. In incomplete runs, residual stations are **Inaccessible** only when no open directed path reaches them from any fleet anchor; an entered edge's head is its committed anchor. Other residuals are **Unresolved**. This is a reachability check, not a second solver or a claim that capacity and inventory permit completion.

## Files

- `app.js`: serial request/state controller and user actions.
- `api.js`: API transport, timeouts and snapshot boundary checks.
- `geometry.js`: supplied-coordinate layout, bounded road faces, trace animation and incident eligibility.
- `map.js`: MapLibre layer/marker adapter, camera controls and trace-driven motion.
- `map-workspace.css`: full-screen map composition and floating/drawer layouts.
- `vendor/`: pinned renderer, worker, stylesheet, licensing and release provenance.
- `views.js`: metrics, roster, inspector, route sheet and benchmark presentation.
- `format.js`: shared formatting, escaping, CSV, trace ledger, operational summaries, inventory classification and icons.
- `index.html`, `styles.css`, `favicon.svg`: no-build shell and responsive visual system.

## Checks

```sh
node --test frontend/tests/*.test.mjs
```

The browser runner starts its own loopback static server and intercepts the API using `tests/fixture.mjs`. It closes the server and browser on completion. It needs Playwright only as a testing tool, not as a production dependency:

```sh
# If Playwright is installed in this environment:
node frontend/tests/browser.mjs

# Or use an existing installation and Chromium explicitly:
PLAYWRIGHT_MODULE=/absolute/path/to/playwright/index.mjs \
CHROMIUM_PATH=/absolute/path/to/chromium \
node frontend/tests/browser.mjs
```

Captured screenshots and a bounded report are in `tests/evidence/`. All fixture imports live in tests. No API data is fabricated in production. Research provenance and known unknowns are in `docs/research/product-reference.md`.

The self-review and browser checks are part of this worker's assignment. No nested reviewer or helper agent was started. The map redesign also has an integrated backend smoke test: set BACKEND_ROOT to the Python repository and run `node frontend/tests/live-browser.mjs` with the same Playwright/Chromium environment variables. It starts an isolated server serving this frontend, checks a real road closure, and stops its server on completion.
