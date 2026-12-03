# Adversarial review of routing and replay

The six-scooter junction delivery passed on local main. At minute 1, van `v0` was halfway along AB with six scooters. Closing BD and DB preserved its cargo and its minute-2 arrival at B. It entered BC at 2 and CD at 4, then unloaded all six at campus at 6. The independent replay measured **3.6 km and 6 minutes**. The open-road control took **2 km and 4 minutes**.

## What ran

| Source | Check | Result |
|---|---|---|
| Initial main `0866249` | Python discovery before simulation integration | 96 passed. The junction test module could not import `backend.simulation`. Early simulation observations used the local peer implementation. |
| Main `4a2de81`, including the requested `e1d34ff` fixes | Graph, solver, simulator, validator, server and frontend | All 132 existing Python tests passed. All 13 new regressions also passed against these production modules. |
| Main `c2105a2`, with the runner committed | Full test suites, normal `./start.sh`, loopback HTTP, actual Chromium and the original v2 evaluator | All 148 existing Python tests and 16 frontend unit tests passed. The isolated checkout passed 161 Python tests including the 13 additions, with 84% statement coverage across `backend` and `benchmarks`. Health, the 14-scenario catalog, reset, step, event, benchmark and state passed. |
| Main `53ade13` | Final replay of the focused suite after the service and planner refactor | All 13 adversarial tests passed directly against this checkout. |

The desktop browser applied the closure with the map control, reached the detour result, exported benchmark JSON and checked that a benchmark left the live trace intact. Mobile at 390 × 844 had no horizontal overflow. A second browser run used the same server and a junction fixture with a two-minute deadline. At minute 3 the clock had exceeded the deadline, six scooters were still on BC, and Step and Play remained enabled. At minute 6 the van was empty, the status was `late`, and both controls stopped. The application ran locally with Python 3.15.2 and Node 26.3.0. [Archived browser acceptance script](https://github.com/rTexty/scooter-fleet-rebalancing/blob/4c343a7/tests/defense-browser.cjs)

## Shortest-path evidence

The independent Floyd–Warshall oracle checked all 25 ordered junction node pairs, four periods, two weights and four successive road states. **All 800 minimum costs or unreachable results matched.** The states were the original graph, BC/CD repriced to 0.125, both approaches BD/CD closed, and CD reopened.

A separate three-node graph makes stale heuristic data observable. ST takes 6 minutes and measures 4 km. SX and XT together take 19 minutes and measure 1.25 km. X lies nine coordinate units west of S while T lies one unit east. After warming both path queries, a 0.1 traffic factor makes the detour take 1.9 minutes. The old time bound at X was 10 minutes and would incorrectly favor direct ST. At factor 0.2 the observed detour took 3.8 minutes, and factor 1 restored the 6-minute direct path. The shortest-distance result stayed at 1.25 km and its reported duration updated. The same results held when an isolated node lacked coordinates.

For either weight, the router scales straight-line distance by the smallest current edge cost per unit of coordinate displacement. Each edge cost bounds its own scaled displacement. Summing along a path and applying the triangle inequality bounds the straight-line estimate to the destination. A missing coordinate gives a zero estimate. This establishes the lower bound for each fixed cost revision. The tests also exercise invalidation when the bound decreases. [Router](../backend/graph.py) · [Executable witnesses](../tests/test_adversarial.py)

## Execution and replay witnesses

| Input or intervention | Independent observation |
|---|---|
| Reprice the occupied AB to 0.25 after the minute-1 closure | AB still exits at 2. At minute 1, the committed totals are 1 km and 2 minutes, and the van has physically traveled 0.5 km. Load, progress, ETA, inventory and the published prefix survive the update. Exactly one pickup and one drop occur. |
| Set BD to 8 minutes, BC/CD to 5 each and the deadline to 7. Reduce BC/CD to 0.25 while AB is occupied. | The original plan projected minute 10. A hand-written legal witness reaches D at 4.5. The repaired simulation takes the same route and delivers at 4.5. |
| Close both incoming roads BD/CD at 1 | At B, replay returns legal, incomplete, six missing and six aboard. It measures 1 km and 2 minutes. Reopening CD lets that van deliver once at minute 6. With every road removed initially, the empty trace is legal and leaves six missing. |
| Close BD exactly when AB arrives at 2 | The scheduled road change precedes the next entry. A single run and fractional steps produce the same trace. A manual command following an already published entry preserves its committed prefix and replays legally. |
| Set the deadline to 5 or 6 for the six-minute detour | Both traces are legal and complete. Only the six-minute deadline is met. A scheduled closure at 20 also leaves a delivery already completed at 4 valid. |
| Start both vans at A in reversed input order with 12 scooters to transfer | Both vans serve home at 0 and campus at 4, in stable ID order at each station. Four unique services move twelve scooters over 4 fleet km. The local zero-duration AB/BD variant also replays legally and completes at 0. |
| Set each target to its initial inventory, then reduce the yard target from 70 to 69 | Both the graph and standalone replay reject the inconsistent 150/149 input. The validator returns `valid=false` and `complete=false` even though the sum of positive deficits is zero. |

Before the fixes, the unused detour remained unselected and the van finished at 10. The validator rejected the manual arrival-boundary trace and required the minute-20 incident after completion. It certified the 150/149 empty trace, and the original junction fixture lacked the provider's required `distance_model` field. The initial live status also stopped playback before unloading, and zero-duration two-van services violated replay's tie order. Each failure was reproduced and sent to the lead. The regression checks above passed after integration.

## Independent v2 evaluator

The local provider evaluated the runner's exported stop sheets with explicit edge IDs on every stop. All nine supplied `edge_*` controls passed for greedy, hill climbing and annealing at seed 11 and move budget 60. In all **27 runs**, both evaluators agreed on completion, final inventory and truck loads, outstanding demand, distance and makespan. For the custom junction, the same minute-1 closure was supplied to the provider after the live run. The provider confirmed the detour's 3.6 km and 6 minutes. With a five-minute deadline it raised `v0: deadline exceeded`. The internal replay retained the physical delivery and returned `deadline_ok=false`. Provider evaluator SHA-256 was `20aafab6e95d3930856facebdc01c571ba0c60bfcc03573743e2cca2ec432e09`.

**A stranded van exposes a limit of the stop-sheet format.** When BD and CD close at minute 1, the last actual service is the home pickup. The van then travels AB and stops at B, which has no station. The exported sheet ends at home. Both evaluators report six aboard, six missing and incomplete. The trace measures **1 km and 2 minutes**, while the provider measures **0 km and 0 minutes**. Use the trace for executed costs in this case. A provider cost comparison requires a representable final traversal.

Run the focused checks from the repository root with `python3 -B -m unittest discover -s tests -p test_adversarial.py -v`. The external comparisons cover the nine named edge controls and the junction witnesses. They provide no fleet-wide optimality or full-corpus claim.
