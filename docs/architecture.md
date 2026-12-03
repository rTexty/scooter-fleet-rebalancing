# Architecture
A browser and one loopback Python process run the demo. The Manhattan dispatcher runs routing and playback on bundled road data. Its background tiles come from OpenFreeMap. The command-line replay runs offline. Each reset starts one independent simulation. The browser requests explicit clock advances; pause means no more advances. GET state reads the current state without advancing time. Event and step mutations share the server lock. A benchmark uses private simulation instances so experiment resets cannot interrupt the projection.

| Component | Responsibility | Handoff |
|---|---|---|
| Scenario | Directed topology, distances, slot weights, stocks, target counts, fleet and event schedule | Validated JSON with string IDs |
| Graph | Edge availability and travel cost for current period | Actual edge IDs, time, distance and expansion evidence |
| Allocation and search | Split transfers, reserve stock and deficits, assign stops, propose alternatives | Immutable completed prefix plus editable future stops |
| Simulator | Timestamped edge admissions and exits, inventory transfers and event ordering | Snapshot and execution trace |
| Independent validator | Replay recorded actions against the original scenario | Legal trace, balances, deadline and recomputed fleet metrics |
| API / map | Input checks, serialize writes, render vehicle interpolation between real snapshots | User can inspect costs and inject events |
| Batch runner | Repeat algorithms on identical cases and seeds | Original routes, CSV/JSON and comparisons |

See contracts.md for the common incident example and field-level definitions, and mathematical-model.md for objective ordering. A live demo exposes exogenous closures only when they fire. Static benchmark files may contain the incident schedule for reproducibility.

