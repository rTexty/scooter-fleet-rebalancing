# Frontend acceptance evidence

Captured and reviewed on 2026-12-02 in installed Chromium, using Playwright. Switchyard screenshots use the explicitly labeled **browser test fixture**, confined to `frontend/tests/`. They are not measurements of the production solver.

## Passing checks

- 21 focused Node tests: graph coordinates and bounded faces, missing-coordinate topology, committed-edge position, corner-respecting animation, first edge entry, no invented trajectory without trace evidence, incident eligibility, actual-load route projection, repeated/fractional edge traversal pairing and service order, fleet metrics, directed reachability and residual inventory states, HTML/CSV safety, HTTP error handling and nested response validation.
- Eleven browser journeys: initial rendering and live metrics; entered-edge closure; future-route closure/traffic/reopen/incident shortcuts; meaningful station names and solver history; playback/speed/slot/strategy/reset; remaining/executed route CSV and snapshot export; benchmark comparison/export; responsive/projector/reduced motion; failure/reconnect/keyboard selection; inaccessible/unresolved inventory and incomplete estimate; service-absent empty state.
- No JavaScript page errors and no external runtime requests in the fixture browser run.
- 25 actual fixture station markers, four vehicle markers, and 16 bounded graph faces; labels do not collide.
- Layouts checked at 1440px desktop, 768px tablet and 390px mobile. Projector controls fit at both 1920 × 1080 and 1280 × 720. Tables scroll within their container; the page has no horizontal overflow.

The focused unit coverage run reported approximately 90% lines and 88% branches including its test fixture; each imported production module has over 80% line and branch coverage. The browser run covers over 85% of each production module's source offsets using Chromium V8 coverage, unioned across page reloads; this is a source-offset measurement, not a line-coverage claim. Per-module figures and exercised API payloads are preserved in `browser-report.json`.

## Images

- `desktop.png`, `mobile.png`, `tablet.png`, `projector.png`: final responsive compositions.
- `projector-720.png`: compact projector composition with playback visible at 1280 × 720.
- `execution-ledger.png`: actual entered/exited timestamps, durations, edge lengths and service load changes.
- `incomplete-inventory.png`, `incomplete-mobile.png`: residual stock with graph-proven inaccessible versus unresolved station states.
- `closure.png`: closure during traversal with six scooters still onboard.
- `reroute.png`: actual returned remaining path, before/after changed route, distance/time deltas.
- `solver.png`, `benchmarks.png`: convergence and comparison with incomplete outcomes visible.
- `service-error.png`, `no-service.png`: last-confirmed-state recovery and honest initial empty state.
- `reference-overview.png`, `reference-vehicle.png`, `reference-comparison.png`: browser-operated Rebalance research.
- `reference-geotab.png`, `reference-samsara.png`: publicly visible vendor documentation/presentation, not authenticated dashboard sessions.

## Self-review

All operational data enters through the local API. Production modules never import the fixture or fetch outside the origin. Dynamic text is escaped; CSV cells that could be interpreted as formulas are neutralized. Requests are serialized, failed mutations stop playback, response structures are checked before accepting new state, and reconnect does not reset a valid service state. Current versus projected inventory/distance and executed versus remaining stops stay distinct. No external code or visualizer was copied.

The small-text design findings were addressed by raising UI labels and supporting copy to at least 12px. A later hook review added 12px right inset to metric cells and saved three narrow design exceptions through the Impeccable CLI: the established Inter/system sans stack, hatching that identifies incomplete benchmark bars, and unavailable-value em dashes. These are recorded in `.impeccable/config.json`; no whole file or whole rule was disabled. Map labels use an intentional fixed screen size, hide when they would collide, and retain full accessible names and titles. Keyboard road selection and reduced-motion behavior were exercised. An automated full WCAG/axe audit, physical mobile hardware and physical projector were not tested.

The refinement was reviewed against the contract, coordinator clarification and latest backend snapshot code: `balanced` is a station count, `traveled_km` is the in-flight odometer, `destination_eta` is the absolute service arrival, and `eta` is the occupied edge exit. Older responses show explicitly labeled committed distance and unavailable destination ETA. Makespan remains labeled committed. The trace ledger never reuses current traffic to infer past travel time. The reachability classifier uses directed open roads and preserves the entered-edge commitment; it does not claim solver feasibility. Browser screenshot review caught and corrected a 720p playback overflow after adding the compact metrics line.

## Remaining integration gate

Run against the actual Python service after integration. In particular, verify `junction` with six scooters on AB at minute one and a BD closure producing BC/CD only after reaching B, with one final unload and independently validated inventory. Frontend fixtures establish presentation and protocol behavior; they do not prove backend routing or simulation correctness. No push, deployment or external publication was performed.
