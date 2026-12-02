# How to explain the planner
1. At a decision point, compute the surplus and deficit for each station. Already loaded scooters belong to the fleet and can satisfy a deficit. An occupied edge contributes an immutable endpoint and ready time to its van's next planning state.
2. Build candidate plans from parallel earliest availability and serial vehicle orderings. Greedy construction reserves pickup and delivery quantities, splits loads at capacity, and excludes unreachable legs. Compare the constructed candidates with the same score used in search.
3. For each leg, query both the minimum-distance and minimum-time path on the currently known directed graph. Rank the resulting choices by lateness of this arrival, then length, travel time and deterministic edge tie order. This two-path choice bounds computation and may omit an intermediate trade-off path.
4. Hill climbing examines deterministic assignment, segment, ordering and quantity changes. It takes the first strict improvement and restarts the neighborhood around the new incumbent. It stops after its candidate budget or a pass without improvement. Simulated annealing draws seeded moves, cools its temperature and may accept a worse current route. It returns the best lexicographically ranked plan encountered.
5. The objective first compares unassigned demand, then lateness, fleet distance and makespan. The weighted energy used for annealing acceptance does not replace the incumbent comparison. Inspector rows describe candidate evaluations and whether a move was accepted. In particular, a rejected candidate can have a smaller distance and worse feasibility.
6. Replanning uses only released information, current stock and next decision anchors. An edge that was already entered retains its cost and permission to finish. Replaying a candidate optimizer route alone would miss this execution constraint. See contracts.md for the trace used to check it.

## Limits
A fixed move budget bounds evaluations rather than CPU time. A hard graph can cost more per evaluation. Per-leg shortest-path optimality does not imply a globally optimal pickup-and-delivery schedule. A feasible greedy incumbent provides a fallback for search under the nominal known road state; an unexpected closure can invalidate its remaining route. The control in research/benchmark-methodology.md has an exact hand-calculated optimum.


## Road search and measured choice

For a fixed revision of the directed graph and a chosen cost, let k be the minimum cost of an edge divided by the Euclidean separation of its endpoints, considering positive separations. A* uses k times straight-line separation to the destination. Each edge costs at least its scaled separation, so the triangle inequality gives an admissible, consistent estimate. Missing coordinates or a zero minimum reduce the estimate to zero. Cost updates invalidate both path and heuristic caches. Full-route evaluation also tries the time-oriented selection of legs when ranking a candidate.

Hill climbing is the release default. On 1,000 supplied cases with seed 0 it averaged 43.32 km and 54.70 minutes, against 45.23 km and 70.91 minutes for greedy. All strategies completed all cases on time. On three original cities across three seeds, hill also had the lowest mean distance (34.31 km), while greedy had the earliest mean finish (43.05 minutes versus 48.56). The distance-first choice reflects the stated objective. The shared experiment uses one seed per case and establishes no guarantee for a new city.

[Paired measurements](../benchmarks/results/common-v2.csv) · [Local trials](../benchmarks/results/base/summary.csv)
