# Frontend acceptance evidence

The Downtown location editor is covered by the [current interaction report](point-editor-report.json), [desktop capture](points-draft-desktop.png) and [mobile capture](points-mobile.png). The editor waits for the map click or tap, keeps the camera still and applies the chosen spot independently of the van’s roadside stop.

## Historical Google Maps starter evidence

- `google-setup-desktop.png`, `google-setup-mobile.png`: actual local key-entry UI at 1440×1000 and 390×844, inspected after capture.
- `google-upstream-desktop.png`: actual official hosted Google Trips Layer sample, **not the local Switchyard integration**. Chromium's software renderer fell back from vector to raster; native Google imagery and red/blue trip paths were visible. A `networkidle` wait timed out because the map kept issuing requests; the screenshot was nevertheless captured and visually inspected. This does not verify local vector/3D rendering.
- `google-browser-report.json`: historical provenance and controller checks for commit `44027d3`. The owner subsequently replaced this approach with OpenFreeMap; the Google loader and key UI are no longer in the application.

## OpenFreeMap replacement

The current map uses deck.gl's ready-made OpenFreeMap Dark style and its original New York taxi/building datasets. `openfreemap-desktop.png`, `openfreemap-flat.png` and `openfreemap-mobile.png` show the actual local application with real remote map tiles, labels, 996 trips and 999 buildings. Test observations expose renderer instances only inside the browser test; no map or trip renderer is mocked.

`openfreemap-network-error.png` records an intentionally blocked tile service. `openfreemap-browser-report.json` records actual geographic feature counts, shared-canvas rendering, remote response status, playback/camera checks, responsive behavior, reduced motion, error recovery and V8 source coverage. The offline operational API is not involved in this sample. Chromium uses software WebGL in these checks; physical projector and mobile GPU performance are unmeasured.

All 26 unit tests and six real-map browser check groups pass. Source-offset coverage is 84.8% for setup and 96.1% for playback. Desktop, flat and mobile screenshots were visually inspected. The design detector's only finding was unused upstream geolocation pulse CSS; a narrow `pulsing-dot` exception is scoped to `frontend/map-demo/index.html`, which never creates a GeolocateControl. No contrast or whole-file rules were disabled.

## Geographic live simulator

The default `map-demo/` page now runs the integrated Python simulator on geographic variants of the existing fleet scenarios. The original taxi example is retained separately at `map-demo/sample.html`. The owner requested no buildings: the simulator has no extruded building layer or building-data request, and the OpenFreeMap building source layers have `visibility: none`.

The road extract provides 166 OSM nodes and 272 directed edges. Street geometry and one-way directions are checked against the pinned extract. Existing inventories, target profiles and vehicle capacities are preserved; station placements and travel rates are explicitly modeled. All 36 combinations of three scenarios, four time slots and three strategies finish with independently validated traces, conserved inventory and empty vans. Four Python test methods cover these combinations, actual entered-edge closure/traffic preservation, geographic integrity and the launcher's retained same-origin protection/CSP. All 30 Node unit tests pass.

`simulator-browser-report.json` records eight browser check groups against the actual Python backend and real MapLibre/deck.gl/OpenFreeMap renderer. They include native map road picking, closure/traffic/reopen, entered-edge load/progress/ETA preservation, pause/speed/step, keyboard markers, actual CSV and snapshot export, slot/strategy reset, isolated benchmark comparison, mobile/reduced motion, service interruption, invalid-geography rejection, reconnect without reset, complete execution and reset. Only explicit failure cases intercept API responses; no fixture produces normal simulation state. Browser source-offset coverage is recorded per production module in that report.

Reviewed screenshots: `simulator-desktop.png`, `simulator-mobile.png`, `simulator-mobile-inspector.png`, `simulator-closure.png`, `simulator-ledger.png`, `simulator-metrics.png` and `simulator-comparison.png`. The final desktop/mobile images show streets, fleet paths, stations and vans without buildings. Chromium uses software WebGL; performance on physical mobile/projector GPUs remains unmeasured. The normal runtime contacts only the local backend and `tiles.openfreemap.org`.

The historical sample's unused vendor geolocation pulse warning retains the same narrow exception after moving its HTML to `sample.html`. No GeolocateControl is instantiated; no whole-file or contrast rule is suppressed. No push or external publication was performed.

## Screen anchoring and replay regression

The owner reported that vehicles were detached from streets. Earlier browser checks validated geographic coordinates but did not compare the visible marker centers with the projected screen positions; that missed a real rendering defect. Updating `className` removed MapLibre's positioning class, leaving markers in normal document flow with offsets up to **342.43 px**. Accepting a step also rendered minute 1 before replaying from minute 0, creating a visible backwards jump.

`motion-before.json` preserves the failing real-backend run. After preserving renderer-owned classes and initializing replay at the previous minute, `motion-browser-report.json` records a maximum **0.64 px** screen error (normal pixel rounding) and no backwards replay samples. The test measures all station/vehicle marker centers on tilted, rotated/zoomed/panned and mobile maps using the actual renderer, with no simulation fixture. `motion-step.png`, `motion-camera.png` and `motion-mobile.png` were visually inspected after the fix. Physical-device GPU performance remains unmeasured.

## Map-first refinement, 2026-12-03

The owner approved the critique and requested Unslop and Emil design engineering. The pass replaces bright panels with graphite surfaces, moves playback into a lower dock, separates reset into Setup, reduces balanced station symbols while retaining 44px targets, and distinguishes dashed planned routes from solid executed trails. A selected van exposes actual stop numbers and a readable stop list. The mobile inspector collapses, and keyboard/reduced-motion interactions skip transitions.

The regression was red before implementation because selecting a van stopped playback. It now verifies continuing playback, monotonic display time during selection, route emphasis, actual remaining-stop markers, road draft preservation and mobile sheet behavior. Repeated replay also exposed a first-frame timestamp slightly earlier than animation initialization; progress is now bounded to zero as well as one. Existing DOM anchoring checks continue to pass within 0.66px at the tested camera positions.

All 30 Node tests and all eight real-backend browser groups pass. That broader run reports source-offset coverage of 88.1% for the controller, 94.7% for the map, 95% for geography and 94.5% for panels. Browser evidence is actual Python state; no fixture drives normal rendering. The source/API security boundaries and geographic inputs are unchanged. The mobile detector initially caught an 11px note; it was increased to 12px, and the repeat scan reported no findings. No new detector ignores were added.

## Freeform scooter points — 2026-12-03

The new `point-editor-browser.mjs` uses an isolated actual Python server and real MapLibre/deck.gl rendering. Two map clicks inside pinned OSM buildings create an 8-scooter pickup and an 8-scooter delivery. Vans service the road-side nodes, while physical point markers stay off-road. The recorded trace contains pickup and delivery at approximately 1.113 and 1.580 minutes; the actual-route CSV includes both services. No fixture drives the UI. Only an explicit rejection test intercepts the layout API.

- `points-draft-desktop.png`: authored physical points, dotted on-site connectors, hollow road stops and stock validation.
- `points-running.png`: actual van travels on real OSM geometry to its road-side approach.
- `points-service-ledger.png`: actual road traversals and pickup/dropoff service record.
- `points-mobile.png`: 390×844 editor; selected point remains in the unobstructed map above its sheet.
- `point-editor-report.json`: cancel/rejection preservation, actual service/export, custom benchmark, mobile interaction and replacing an existing custom graph.
- `point-python-coverage.json`: trace-based executable-line coverage, including HTTP server threads; explicitly excludes command-line `__main__` blocks.

All 30 Node unit tests and 12 Python test methods pass, including the 36 existing scenario/period/algorithm combinations against the independent validator. The eight general browser groups and focused marker/motion regression also pass (maximum marker projection error 0.654px; no backwards replay). New geometry/authoring functions report 99.3% executable-line coverage, launcher functions 96.3%, and footprint extraction functions 94.9%. Browser source-offset coverage is separately recorded in the editor report. These are scoped measurements, not a whole-project coverage claim.

Desktop draft, running and mobile screenshots were visually inspected. Static Impeccable scans of the new editor and HTML returned no findings; no detector exceptions were added. The local preview server was updated with the previous run reconstructed and checked: minute 23.25, inventory, vehicles, all 443 trace rows, closures, traffic and remaining routes match exactly. User live state was not used for mutation tests.

Direct implementation review (one-agent owner rule):

| Before | After |
| --- | --- |
| Stations could only be inspected. | The Points draft supports map placement, stock/target editing, removal and explicit new-run application. |
| Off-road clicks had no service location. | Actual OSM footprints choose an unobstructed facade approach; directed road splits preserve length and time. |
| A custom catalog ID could be reused with stale clickable roads. | A deterministic layout revision refreshes both route rendering and the native road hit-test source. |

Limits: only the loaded Lower Manhattan graph; no surveyed entrances/loading permissions; on-site transfer remains instantaneous. Draft application explicitly starts a new run, and custom layout storage lasts for the server process. Physical phone/projector hardware was not tested.

## Direct quantity controls and vehicle symbols — 2026-12-03

The same real-backend editor suite now verifies native increment/decrement controls, zero/1000 bounds, immediate actual-count badges, real temporary route previews without changes to the live run, and scooter/truck SVG markers. Python integration checks compare preview routes to the applied layout and assert that preview publishes no custom catalog entry. Desktop and mobile screenshots above were refreshed and visually inspected; captures now await basemap tiles and render frames. New editor source-offset coverage is 94.1%; the map adapter is 91.2% in that suite. Source Impeccable scans returned no findings; no detector exception was added.

| Before | After | Why |
| --- | --- | --- |
| Small plain fields and always-visible access explanations. | 44px − / + buttons, direct input, compact disclosure and a station editing shortcut. | Adjust stock without repeatedly selecting text; keep the two quantities in view on mobile. |
| Numeric dots and arrow/number van badges. | Parked scooter icons with actual stock counts; overhead cargo trucks with road-aligned headings. | Recognizable objects retain operational colors and IDs. |
| Drafts showed only on-site connectors. | Access-road highlights and real solver route previews. | New points visibly connect to roads before starting a fresh run. |

The preview service was integrated without modifying the peer backend. The local server update preserved minute 28.25, inventory, vehicles, all 481 trace rows, closures, traffic and remaining routes. No live mutation was used as a test.

Final interaction screenshots are `motion-step.png`, `motion-selection.png`, `motion-mobile.png` and `motion-mobile-inspector.png`. Large and narrow viewport captures and their measured bounds are `refined-1920.png`, `refined-320.png` and `refined-layout-report.json`. Chromium uses software WebGL; physical touch-device and projector performance are not measured.

## Dispatcher menus — 2026-12-03

The owner clarified that the live map should present the business product, with algorithm selection and comparison removed. The main workspace now has Locations, Trucks and Overview. The old comparison screenshot and research descriptions above document previous versions, not current live-map capabilities.

| Before | After | Why |
| --- | --- | --- |
| Five dock sections, algorithm selection, comparisons and single-step controls. | Three operational sections, Start/Pause, and a separate plan-settings button. | Keep the map and dispatch work primary. |
| Changing an option immediately reset the run. | Choose a starting plan and service window, then explicitly Apply plan. | Browsing or cancelling settings preserves the run. |
| Technical timings, diagnostic export and an execution table as the primary result. | Stock remaining, time left, trucks driving, actual/planned distance and completed pickups/deliveries. | Show operational outcomes; retain detailed road history in a disclosure and CSV download. |
| The whole location editor scrolled, including Apply. | A scrolling body with a pinned Apply footer and visible stock steppers. | Keep the main action accessible on a phone. |

The updated real-backend browser suite verifies eight groups, including explicit settings application, no comparison requests, road operations, route CSV, recovery and completion. Five editor groups verify actual pickup/delivery, unchanged live state during drafts, and mobile controls: both quantity fields remain above the footer, and Cancel, Apply and the stepper buttons pass center-point hit testing. Thirty Node tests pass. The motion suite retains subpixel screen anchoring and monotonic replay. Browser failures are the only mocked API responses; normal runs use the actual backend and renderer in isolated server processes. No test writes to the user's running preview.

Current screenshots were visually inspected: `simulator-settings.png`, `simulator-metrics.png`, `simulator-mobile.png`, `simulator-mobile-inspector.png`, `points-draft-desktop.png` and `points-mobile.png`. Inspection caught and corrected a clipped target quantity and map tools overlapping the mobile sheet. Source Impeccable scans returned no findings; no new ignores were added. Direct review covered removed DOM callers, internal default-method selection, input validation, escaping, draft cancellation and retained exports. The backend and historical offline UI were not changed. Physical phone/projector hardware remains untested.
