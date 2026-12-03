# Switchyard geographic simulator

The approved deck.gl + MapLibre + OpenFreeMap map now runs the actual Switchyard Python simulator. The default page shows geographic fleet scenarios, not the taxi animation. The original, explicitly labeled NYC taxi sample remains at [examples/taxi](../examples/taxi/index.html).

## Run

[Open the public prototype on Railway](https://acceptable-respect-production.up.railway.app/). For a separate local simulation, start your own server.

From the repository root, run `./start.sh` and open <http://127.0.0.1:8765/>. Python 3.10+ and a WebGL2-capable browser are required. No package install, build, key or billing account is needed. The taxi rendering example can run on a static server. The dispatcher uses the Python service.

`serve.py` imports the existing `backend.server.create_server` and runs it against this frontend and the geographic scenario catalog. The simulation, solver, validator, serialization and same-origin write checks are reused unchanged. Launcher-only authoring and preview endpoints extend the existing API; the integrated repository is unchanged. The launcher binds to loopback and allows only `tiles.openfreemap.org` as an external map host.

## Operations

- Start, pause, resume, playback speed and reset. At 1×, playback advances 0.25 simulation minute per second plus server compute time. Hidden tabs pause. Reduced motion uses discrete confirmed positions.
- The default Downtown area has 523 junctions and 898 directed sections across 111 named streets. Three smaller course presets keep the original 166-junction graph. All support four service windows. Under Trucks → Change fleet size, start a new run with 2–12 empty capacity-ten vans. Six or more is a custom fleet. The geographic UI uses hill climbing. The benchmark runner also supports greedy construction and simulated annealing.
- Actual inventory markers and van loads, actual traveled distance, projected distance/finish, elapsed and committed makespan, active vans, onboard/system scooter counts, traffic and event solve latency.
- Click a van or station for details without pausing playback. A selected van highlights its numbered remaining stops, dashed plan and solid executed trail. Overhead cargo-truck icons rotate along the projected road direction, including camera rotation; fixed badges identify each truck. Scooter icons show actual inventory counts with shortage/surplus/balanced colors. Native 44px marker buttons and the Trucks panel provide keyboard access. Street search and the direction selector provide a keyboard alternative to map picking.
- Playback and elapsed time live in the lower dock; restart is in Plan settings. Mobile details can be minimized to their header. Keyboard actions and reduced-motion mode omit panel transitions. Live updates preserve a traffic value while its input is focused.
- Open Roads to highlight available segments, search a named street and change access or traffic for the entire street. Select a section on the map or under Individual sections for finer control. An entered edge retains its original exit time and load; replanning starts at the next eligible junction.
- Remaining stops, executed enter/exit/service ledger, actual-route CSV and snapshot export. Unfinished edges are explicitly marked; their full distance is committed, not claimed as completed travel.
- Use the standalone benchmark runner to compare three strategies on the same geographic scenarios, with independent validation and CSV export. The current live run is unchanged.
- Failed writes stop playback. Reconnect reads the current server state without resetting it. Missing geography never falls back to invented city coordinates.

## Place your own scooter points

Open **Locations → Add on map**, then click or tap a spot inside the outlined Lower Manhattan area. The marker appears at that spot and the camera stays put. To place with the keyboard, activate **Add on map**, pan with the arrow keys and press Enter at the crosshair. Escape cancels placement. Selecting a location from the list brings it into view. Select a scooter and use the native **− / +** buttons or type directly into **Scooters here** and **Leave here**. Starting stock above the target requires pickup; stock below the target requires delivery. Buttons respect the 0–1000 bounds, work from the keyboard, and update the marker count immediately. A station's ordinary inspector also has **Edit scooters**, opening that point directly. Clear/remove affects the draft only. Cancel/Escape leaves the current simulation intact. Access details are collapsed so quantities remain the primary controls.

New points highlight their actual access road immediately. Once pickup/delivery totals balance, a debounced preview uses the same real simulator and shows colored dashed truck routes before application. Preview requests never publish a case or modify live state/catalog. Edits invalidate previous routes; late responses cannot resurrect a closed or changed draft. Existing run incidents are hidden during this preview because applying a layout starts a fresh run. The dotted on-site connector remains distinct from the drivable road route.

The draft starts from the scenario's starting quantities, not the current in-flight inventory. **Apply locations** explicitly resets time and starts vans at their scenario starting locations. It creates a `custom_layout` catalog entry, compatible with ordinary play/step, incidents, reset, period changes, comparison and trace/CSV exports. Custom targets remain fixed across periods. A page reload retains the layout while this server is running; server restart discards it. Snapshot export includes the authored coordinates and access geometry.

Up to 50 points, each with integer quantities from 0 to 1000. Starting station stock plus initial van loads must equal wanted stock. The editor displays the exact mismatch and prevents starting until it balances; no inventory or warehouse is invented. A balanced total alone does not guarantee completion before the scenario deadline.

An authored point retains its physical longitude/latitude. Its service node is a separate projection onto an actual drivable road segment. For a point inside a known OSM building, the resolver tries facade segments in order of distance from the point, choosing the closest side with an unobstructed approach to a supported road. It checks footprint interiors, including courtyards, and rejects approaches crossing other buildings. An outdoor point uses the nearest unobstructed road projection. There must be a road within 250 m of the access origin. No approach is fabricated when none exists.

The original road is split at the service location, including its exact reverse where present. Direction restrictions, curved geometry, total distance and all four period costs are preserved. No connector is added to the drivable graph. The hollow stop is where the van arrives; the dotted connection shows on-site access to the physical point. Buildings stay visually hidden. On-site transfer is instantaneous in the existing model: these are geometric approaches, not surveyed loading bays, doors, parking permissions or verified pedestrian paths.

### Launcher-only authoring API

- `POST /api/point`: `{scenario_id, coordinate: [longitude, latitude]}` returns `{coordinate, edge_id, segment, fraction, street, building_id, facade, access_m}`. Read-only preview; `scenario_id` must name an original geographic scenario.
- `POST /api/layout`: `{scenario_id, algorithm, period, points: [{id, longitude, latitude, available, target}]}` returns the normal actual simulation snapshot. The server independently validates and resolves every point, ignoring no unknown fields. Invalid requests return 400 and retain the prior simulation/catalog. Same-origin writes, strict JSON and body-size limits come from the existing server.
- `POST /api/layout/preview`: same validated body and normal simulation snapshot as `/api/layout`, but creates only a temporary simulation and leaves the current run/catalog unchanged. The frontend displays its planned paths and discards stale responses. No client-side substitute solver is used.
- `scenario.layout_base` identifies the original scenario; `layout_revision` hashes the authored points so replacing the same catalog ID refreshes the clickable road graph. Each custom station includes physical coordinates and public `access` geometry; `node_id` refers to its drivable stop. Preview edge/segment indices are omitted from persisted station metadata because splitting changes edge IDs.

Authoring serializes against stepping and benchmark execution with the service's existing locks. It constructs and snapshots the actual simulator before atomically publishing the new case. Only the single custom catalog entry is replaced; existing cases stay intact. The launcher adapter uses the existing service's internal state fields to make this atomic, so changes to that peer service need the integration test.

### Design and verification decision

Scope: point editor/controller/map markers, geometric road attachment, launcher request validation and atomic publication, actual trace exports, unit/integration/browser tests and this existing documentation. No solver rewrite, new map provider, public deployment or runtime routing service.

Alternatives reviewed directly under the owner's one-agent rule: snapping to junctions cannot satisfy near-facade stops; drawing a straight drivable connector would send vehicles through buildings; mutating an occupied edge during live insertion risks breaking committed traversal times. Draft authoring plus an explicit new-run action preserves those invariants and supports arbitrary balanced layouts on the loaded map. A separate Goldfish/council agent review was not run under that rule.

Acceptance: off-road point and road stop stay distinct; footprint access avoids interiors; directed splits preserve costs; real vans pick up and deliver actual stock; rejected/abandoned drafts preserve the run; reset, compare, reload and exports use the custom layout; mobile selection stays above its sheet; no browser errors or horizontal overflow.

## Geographic evidence and simulation assumptions

`osm-roads.json` is a compact road-only extract of the [OpenStreetMap API](https://api.openstreetmap.org/api/0.6/map?bbox=-74.012,40.707,-74.000,40.716), retrieved on 2026-12-02. It records the original XML SHA-256, source URL, OSM way/node identifiers, names, one-way/access tags and coordinates. © OpenStreetMap contributors, [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/); see [attribution](https://www.openstreetmap.org/copyright). The extracted road data and derived geographic graph are offered under ODbL 1.0. This data does not alter the licenses of the application code or vendored renderers.

`osm-buildings.json` contains 658 building footprints from the **same pinned XML**, with matching SHA-256 and provenance. Multipolygon outer chains are joined and courtyard holes retained. The server reads it locally for point approach calculations; it is not a map rendering layer. Regenerate with `python3 frontend/map-demo/build_footprints.py /path/to/the-pinned-extract.osm` (a different source hash is rejected). The same ODbL attribution applies.

The three original presets use a routable component with **166 nodes and 272 directed edges**. Geometry follows original OSM way vertices. Distances sum geodesic segment lengths. Explicit one-way and access restrictions are preserved; the bounded graph omits exits outside the extract and does not model turn restrictions. It is a simulation graph, not a navigation service.

`scenarios/manhattan_{easy,medium,hard}.json` retain inventory, target profiles, capacity, seed and fleet size from the existing Mill District, Canal Bend and Volga Heights scenarios. Their source IDs and hashes are recorded in each scenario. Stations are assigned to actual road junctions, with street names from OSM. Period travel rates are derived from the source scenarios' total travel minutes per kilometer. Station placement, demand and traffic are **modeled inputs**, not measured NYC operations. No production fixture or fabricated snapshot is used. The existing scenarios remain unchanged.

To regenerate from the pinned road extract:

```sh
python3 frontend/map-demo/build_scenarios.py --backend /path/to/ITAI_hack
```

To refresh deliberately, download the source XML and also pass `--xml /path/to/extract.osm`; review changes to streets and connectivity before committing. Public API limits may require a smaller area; the checked-in graph needs no runtime OSM download.

## Reused map foundation

- [Official TripsLayer example](https://deck.gl/examples/trips-layer), [pinned source](https://github.com/visgl/deck.gl/blob/0b3c1abee870bd295fd2e4a5f775761ef49376a6/examples/website/trips/app.tsx): ready-made OpenFreeMap Dark style and map integration. At the owner's request, the simulator removes the 3D building layer and hides every basemap layer sourced from buildings; only the separate taxi sample retains its original buildings.
- [Official MapLibreOverlay integration](https://deck.gl/docs/developer-guide/base-maps/using-with-maplibre), interleaved shared WebGL2 canvas.
- Original [deck.gl-data](https://github.com/visgl/deck.gl-data/tree/632cedcf16dcc5e822966ae9d45c27876c93780d/examples/trips) buildings and taxi data, MIT repository license in `LICENSE.data`. The taxi example loads its own original routes.
- deck.gl 9.4.2 (MIT) and existing MapLibre GL JS 6.20.0 (BSD-3-Clause), locally vendored with notices.
- The original sample adapter retains its Google Apache-2.0 notice and `LICENSE.google`. There are no Google requests or credentials.
- `provenance.json` retains exact source revisions and hashes for upstream sample assets.

Only tiles, sprites and glyphs require internet. All simulation, routes and data processing run locally. The simulator does not load the sample building or taxi datasets. OpenFreeMap's public service has no SLA; this app does not download map regions for offline use. Physical mobile/projector GPU performance is unmeasured.


### Downtown coverage

The expanded preset and its building footprints are bundled locally. It includes 111 named streets in the bounding box 74.016° W to 73.997° W, 40.703° N to 40.722° N. One-way direction, excluded access tags and the strongly connected road graph follow the same import rules as the original presets. Access and traffic are simulation controls. Live city restrictions and turn restrictions are outside this model.

All nine Downtown benchmark runs finished within the deadline with zero remaining imbalance. [Results by strategy and seed](../../benchmarks/results/manhattan-downtown.csv).

The scenario records the five OpenStreetMap API source URLs and the SHA-256 of each input in `geography.sources`. To regenerate the data, supply the four XML tiles in the order listed by `build_downtown.py`, followed by the full footprint relation XML. The three original benchmark files are separate. © OpenStreetMap contributors, [ODbL 1.0](https://www.openstreetmap.org/copyright).

## Verification

```sh
node --test frontend/tests/*.test.mjs
BACKEND_ROOT=/path/to/ITAI_hack python3 -m unittest discover -s frontend/tests
BACKEND_ROOT=/path/to/ITAI_hack \
PLAYWRIGHT_MODULE=/absolute/path/to/playwright/index.mjs \
CHROMIUM_PATH=/absolute/path/to/chromium \
node frontend/tests/simulator-browser.mjs
BACKEND_ROOT=/path/to/ITAI_hack \
PLAYWRIGHT_MODULE=/absolute/path/to/playwright/index.mjs \
CHROMIUM_PATH=/absolute/path/to/chromium \
node frontend/tests/map-motion-browser.mjs
BACKEND_ROOT=/path/to/ITAI_hack \
PLAYWRIGHT_MODULE=/absolute/path/to/playwright/index.mjs \
CHROMIUM_PATH=/absolute/path/to/chromium \
node frontend/tests/point-editor-browser.mjs
```

Python checks cover all 36 scenario/period/algorithm combinations against the independent trace validator, one-way geography, stock preservation and entered-edge incidents. Browser checks use the real backend and renderer; only explicit error cases intercept requests. Evidence is stored under `frontend/tests/evidence/simulator-*`. The historical sample browser check is `map-browser.mjs`.

The focused motion regression also measures rendered marker centers against MapLibre's screen projection after a real step, camera changes and mobile resizing, and checks that replay time never goes backwards. It covers uninterrupted inspection, selected-route hierarchy, traffic drafts and mobile sheet collapse. Preserve MapLibre-owned marker classes when updating visual states; replay new snapshots from the previous displayed minute rather than briefly rendering their endpoint first. Evidence is stored under `frontend/tests/evidence/motion-*`.

## Implementation review

Owner: one direct agent, under the explicit no-nested-agent rule. Scope: geographic inputs, a thin backend launcher, trace/geometry adapter, deck.gl overlay, accessible controls and existing API/format helpers.

Decision review: transplanting local coordinates over Manhattan would misrepresent streets; the selected approach uses genuine OSM geometry and explicitly modeled demand. Reimplementing the solver or proxying writes would duplicate state/security rules; the launcher reuses the actual server. GPU animation must not interpolate directly across intersections: every animated coordinate is derived from entered/exited road geometry and committed timestamps. The strongest limitation is the bounded modeled graph, which is declared in the UI and above.
