# Product reference: Switchyard

Inspected on 2026-12-02. This is product research, not a claim that external products or their algorithms have been independently validated. Switchyard's implementation is original HTML, CSS and native ES modules. No reference code, visualizer, dataset, map tiles or assets are used by its runtime.

## Direct observation: Rebalance

The public [Rebalance application](https://rebalance-eight.vercel.app/) was operated in local headless Chromium at 1440 × 1000. The regular browser connector was unavailable, so browser inspection used Playwright with the installed Chromium executable. Screenshots are in `frontend/tests/evidence/reference-*.png`.

| Interaction | Observed outcome | Limit of the observation |
|---|---|---|
| Dismiss introduction | A geographic map, fleet controls, vehicle rows and station ranking became usable. | No claim about first-visit behavior across other browsers. |
| Pause animation | The control's accessible name changed to play. | Wall-clock timing was not benchmarked. |
| Focus vehicle 1 | The side panel showed that vehicle's stop count, distance, capacity, load profile and route-specific station ranking. | Displayed distance and capacity feasibility were not independently recomputed. |
| Drag within the load chart | The focused panel persisted and animation resumed after the interaction. | Exact scrub position and every load value were not independently verified. |
| Add one cargo van | Fleet count rose from seven to eight; recalculation changed displayed distance, cost and served stations. | This is one observed configuration, not a general algorithm result. |
| Open fleet comparison | A completed comparison appeared, with cost and route duration on different axes, a shift threshold, selected composition, full-coverage wording and an apply action. | The apply action was not activated; all 104 claimed mixes were not independently audited. |

A useful observed failure case: the eight-vehicle selection displayed 223/227 stations served while the prior seven-vehicle selection displayed 227/227. The interface made the incomplete outcome visible. This supports a **feasibility-first comparison** in Switchyard; shorter distance or more vehicles alone must not imply a better result.

### Publicly exposed implementation

Read-only inspection of the public HTML, loaded network resources and its [published JavaScript bundle](https://rebalance-eight.vercel.app/assets/index-BgXUi4b1.js) identified MapLibre GL JS license text, deck.gl identifiers including path/trip layers, DuckDB WASM loading and a station-demand Parquet request. The session fetched CARTO map resources with OpenStreetMap/CARTO attribution. Two map canvases and SVG charts were visible. No source-map directive was found in the inspected bundle.

These observations support a description of the delivered rendering/data stack only. They do **not** establish the exact solver, global optimality, street-level routing accuracy, backend architecture, data freshness, offline guarantees or runtime performance. The page's heuristic/hand-written-solver descriptions remain the author's claims. The minified bundle was inspected temporarily and is not included in this repository.

## Other fleet dashboards

| Reference and evidence | What it establishes | What remains unknown |
|---|---|---|
| [Geotab: The Map](https://support.geotab.com/help/mygeotab/fleet-activity/map/the-map), opened in Chromium and captured in `reference-geotab.png` | Official documentation describes asset/status filters, layers, clustered markers and an asset-details side panel. | The authenticated fleet application was not operated. Actual refresh latency and behavior with a customer fleet were not tested. |
| [Geotab: The Dashboard](https://support.geotab.com/help/mygeotab/reports/managing-reports/the-dashboard), official documentation read through web search | Interactive charts can lead to filtered report data; chart options include downloading. The documentation warns about refresh intervals shorter than report loading time. | Those controls were not exercised in a signed-in account. |
| [Samsara: Routing and Dispatch](https://www.samsara.com/products/telematics/routing), opened in Chromium and captured in `reference-samsara.png` | Public product presentation separates route planning, dispatch/progress monitoring and operational results; it discusses plan-versus-actual comparison. | This is vendor presentation, not an independently operated dispatcher session or verified optimization result. |

## Chart and interaction decisions for Switchyard

1. **Keep the map and ledger connected.** One fleet identity and color appears on the actual road path, numbered marker and roster. Selection opens contextual inspection rather than another page. Station names are preferred; IDs remain stable in event/export payloads.
2. **Separate time and distance.** Kilometers and simulation minutes have explicit units. Convergence charts use one distance axis; benchmark bars compare distance within the same scenario and seed. Separate table columns retain duration and compute latency. The reference's dual-axis comparison is evidence of a tradeoff to communicate, not a chart to reproduce.
3. **Keep feasibility in the result.** Invalid, incomplete and late runs remain visible. Incomplete benchmark bars use a distinct pattern and exact table status; there is no unsupported winner badge or percentage improvement across different scenarios.
4. **Show actual versus planned explicitly.** Top metrics use returned execution metrics. Remaining route rows start from the current vehicle load. Executed service rows come from the trace. Planning has no authority to alter displayed inventory.
5. **Make disruption causal.** Closing a planned future road and choosing a random open road submit the same `/api/event` mutation as direct editing. The inspector exposes affected directions, reported repair latency, distance/time deltas and before/after route details. A vehicle on a closed edge retains its in-flight position and load until the service reports its next state.
6. **Keep exact values accessible.** Charts have labeled units and accompanying exact tables; zeros remain zeros and unavailable values remain dashes. CSV protects spreadsheet formula-like strings. JSON benchmark export preserves returned results.
7. **Offline means no external runtime dependencies.** The app requests only the same-origin local service and its own files. SVG draws the supplied graph and its bounded road faces. Missing coordinates are labeled topology-only. It does not imply a geographic basemap or fabricate streets, districts, inventory or metrics.
8. **Projector and mobile are different layouts.** Projector mode expands the map while retaining controls and metrics. Mobile stacks map, inspector, dispatch list and route sheet; tables scroll locally. Reduced-motion mode skips marker interpolation. Map marker sizes stay readable when zoom changes.

## Acceptance evidence and boundaries

`frontend/tests/core.test.mjs` verifies coordinate geometry, interior faces, in-flight position, junction-respecting animation, actual-load route projection, incident eligibility, escaping and API errors. The [archived browser test](https://github.com/rTexty/scooter-fleet-rebalancing/blob/4c343a7/frontend/tests/browser.mjs) exercised the service protocol with the fixture confined to `tests/`; it checks all controls, road events, names, charts, exports, service recovery, keyboard map selection, projector layout, 768px/390px layouts and absence of external requests. See `frontend/tests/evidence/browser-report.json` and the desktop/mobile/tablet/projector/closure/solver/benchmark captures.

Fixture screenshots are explicitly labeled as test scenarios. They establish frontend behavior and visual quality, not backend solver correctness, independent trace feasibility or live integration. Final integration must run the same UI against the coordinator's actual service, including `junction`: six scooters on AB at minute one, BD closure, then BC/CD without changing inventory before service. No external publication was performed.
