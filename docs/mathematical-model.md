# Scooter rebalancing on a changing road graph

**A successful run reaches every station's target by the end of the current time slot, with legal service actions and empty vans. Among successful plans, minimize fleet kilometres, then makespan.** A road incident can change future decisions. The distance, time and cargo of a traversal already entered belong to the executed plan. These conventions implement the Week 14 brief, printed slides 20–25, and the supplied v2 replay rules. The distance-first tie order is a Switchyard decision. [Course sources and page numbers](research/course-algorithm-compliance.md) · [Benchmark evidence](research/algorithm-research.md#what-the-provider-benchmark-measures)

## Instance and state

Let $G=(V,E)$ be a directed multigraph. Each arc $e=(u,v)$ has a unique ID, positive physical length $\ell_e$ in km, and four positive base durations $\tau_{e,p}$ in minutes. Opposite directions may have different costs and are closed by separate IDs. Each station $i\in S$ occupies a node $v_i$. Junctions without a station support path decisions. Coordinates are optional.

| Quantity | Meaning |
|---|---|
| $a_i,\ g_i$ | Integer initial and target inventories. For v2, $\sum_i a_i=\sum_i g_i=N$, with $150\le N\le200$. |
| $x_i(t),\ b_i(t)=x_i(t)-g_i$ | Actual stock and imbalance at the current decision. Positive $b_i$ is surplus, negative $b_i$ is deficit. |
| $K,\ Q_k,\ L_k$ | Fleet, capacity and actual load. V2 has 2–5 vans, $Q_k=10$, $L_k(0)=0$, and one start node per van. Starts may coincide. |
| $H$ | Deadline in minutes from slot start. The weekday slot maxima are 180 (07:00–10:00), 420 (10:00–17:00), 300 (17:00–22:00), and 540 (22:00–07:00). The instance may specify a shorter $H$. |
| $\mathcal{F}_t$ | Information revealed through time $t$. It contains the active road weights and closures, actual stocks and loads, completed services and entered arcs. A live policy uses only this information. |

During a v2 run the selected period $p$ and targets stay fixed. For generated cases, the targets represent the *next* period while travel uses the *current* period's weights. Movements of individual customers, charging, service time, dock limits and depot return are outside v2. Station targets set the desired final count. Vans may split transfers and visit a station several times. A manual traffic update or reopening in the live application extends v2's scheduled closure events. [Course brief W14, pp. 21–25](research/course-algorithm-compliance.md#what-the-local-records-establish)

At any event, a van is free at $(v,t,L_k)$ or committed to $(e,t_{\rm in},t_{\rm out},L_k)$. In the second case the free-state anchor is $(\operatorname{head}(e),t_{\rm out},L_k)$, while the simulator still shows the vehicle on $e$. A planned stop is a promise of future work. Only an executed stop changes stock or load.

## Routes, operations and feasibility

A route sheet for van $k$ lists stops $(i_j,q^-_j,q^+_j,P_j)$ in service order. Here $q^-_j$ is an integer drop, $q^+_j$ an integer pickup and $P_j$ an ordered list of directed arc IDs from the preceding stop or start. An empty path is valid at the same node. The same station, and the same road, can appear several times.

1. **Enter and travel.** At time $t$, the tail must equal the van's current node and $e$ must be open for entry. Fix arrival $t'=t+\tau_{e,p}m_e(t)$ once, with $m_e=1$ in v2 and a positive live traffic multiplier when applicable. Append one entry and one matching exit. The load stays constant along the arc. A closure affects new entries, including entries at the event time.
2. **Serve.** At node $v_i$, unload before loading. Given stock $x$ and onboard load $L$, require integer $0\le q^-\le L$, $0\le q^+\le x+q^-$ and $0\le L-q^-+q^+\le Q_k$. Apply $x'=x+q^- -q^+$ and $L'=L-q^-+q^+$. Other stations and vans retain their stocks and loads. Service is instantaneous.
3. **Order shared resources.** Replay all vans against one inventory in chronological order. At a shared timestamp, apply road changes before new entries. The provider orders ready vans by truck ID and processes consecutive zero-travel stops of the current van before its next departure. A trace must preserve the order of such actions. This resolves races over the last scooter.
4. **Terminate.** The provider accepts an arrival at $H$ (comparison tolerance $10^{-9}$ minutes), rejects a traversal finishing later and declares completion only when every prescribed stop was served, deficits are zero and loads are zero. Omitted idle vans are valid. A disconnected automatic leg leaves that van's remaining stops unserved. An explicit illegal edge raises an evaluation error. [Provider evaluator, functions and locators](research/algorithm-research.md#what-the-provider-benchmark-measures)

These updates preserve the invariant

$$
\sum_{i\in S}x_i(t)+\sum_{k\in K}L_k(t)=N,\qquad
x_i(t)\in\mathbb Z_{\ge0},\quad L_k(t)\in\{0,\ldots,Q_k\}.
$$

For a complete plan the net sum of executed drops minus pickups at station $i$ equals $g_i-a_i$. The cumulative pickups minus drops for each van must lie in $[0,Q_k]$ after every service and equal zero at its last service. The station totals describe the allocation. Checking them in execution order also establishes whether the stock existed when the van picked it up.

A prefix is physically legal when its node, arc, time, stock and capacity checks all pass. A full benchmark-feasible plan also satisfies the deadline and terminal conditions. Switchyard's independent validator exposes physical validity, completion and deadline compliance separately. A visibly late live trace can be diagnosed, while a provider submission must pass the provider's deadline check.

## What to minimize and report

For van $k$, let $P_k$ be its **executed** list of traversals, including repeats, and $t_k$ its final activity time from slot start (zero for a van idle throughout). At the deadline define

$$
U_H=\sum_i [g_i-x_i(H)]_+,\quad
D=\sum_k\sum_{e\in P_k}\ell_e,\quad
C_{\max}=\max_k t_k,\qquad [z]_+=\max(0,z).
$$

The provider also reports `target_coverage` $=1-U/N$ at the end of its replay and `vehicle_minutes` $=\sum_k t_k$. An initial balanced before/after comparison uses units of scooters. With empty vans the station absolute imbalance is $2U$. With $L$ scooters still aboard, it is $2U-L$ by conservation. A load in transit is not a delivered unit.

* **Full, timely plans.** Enforce physical legality, $U_H=0$, empty vans, fulfilled stops and $C_{\max}\le H$. Minimize $(D,C_{\max})$ lexicographically in km then minutes. Report both coordinates, including trade-offs.
* **Partial service.** If the planner finds no full timely plan, retain the best legal, timely prefix and minimize $U_H$, then compare distance and makespan for equal service. Report unfinished stops, residual cargo, deficit stations and the reason the run stopped. A heuristic failure establishes “no complete plan found within budget.” A proof or an exhaustively solved instance justifies “infeasible.”
* **Late diagnostic.** If an explicitly permitted live run continues after $H$, report both $U_H$ and final deficit, plus lateness $[C_{\max}-H]_+$. The official evaluator does not provide this mode. A late or incomplete row cannot win a kilometre comparison against a complete on-time row.

The outputs are the van-to-station allocation with quantities, the ordered route sheet with actual edge IDs and entry/exit minutes, final stocks/loads, $D$ and $C_{\max}$. Solver CPU or wall-clock latency is a separate quantity from simulated minutes. The provider counts automatic suffix changes. Explicit route sheets prove which edges were taken. Evidence of online computation additionally requires a time-stamped incident and a planner invocation.

## Rolling event decisions

At each road event, arrival or service, freeze the executed prefix and every active traversal. The remaining horizon is $H-t$. Use the actual inventory and project each occupied van to its next junction and committed arrival time. Advance the graph revision for a closure, reopening or changed travel time. A path-cache key must distinguish revision, period, metric and endpoints, or invalidate the affected entries.

**Local repair** keeps stop assignments and quantities. Recompute the affected remaining path from its anchor, price it in both units and replay the suffix against the other vans. Closures away from the planned path may leave it legal. A cheaper reopening or traffic change can make a previously unused route attractive. **Fleet reallocation** becomes useful when the destination is unreachable, projected completion exceeds $H$, service order no longer works with shared stock, or another van can cover the residual demand. Recompute outstanding transfers from actual cargo and inventory. Release superseded reservations, preserve service IDs already executed, and verify the replacement before committing it. A van carrying stock cannot assign that stock to another van remotely.

An event can also leave the released information insufficient to finish. Keep the actual inventory, cargo and trace available for a later reopening. One way to test causality is to run two cases with identical visible prefixes, hiding different future incidents. With the same seed their actions must agree until the first different incident is released. V2 supplies the event list in the case file and calls no online solver. The live input boundary must withhold future events to support that claim.

| Provider control | State at the event | Correct replay for the published route |
|---|---|---|
| `edge_closure_during_traversal` | `v0` has six aboard. It entered `X_D` at minute 2. At 3, `X_D` and `D_X` close. Station `d` still holds 144. | Finish the entered edge at D at 4, then unload six once. Distance 2.0 km, makespan 4, zero automatic reroutes. There is no blocked unentered suffix. |
| `edge_closure_at_junction` | The same road closes at 2, exactly when `v0` reaches X on `A_X`. Six are still aboard. | New entry into `X_D` is forbidden. Enter `X_C` at 2 and `C_D` at 5. Unload at 8. Distance 3.4 km, makespan 8, one automatic reroute. |
| `edge_closure_detour` | At 1, `v0` is on `A_X` with six. Its upcoming `X_D` closes. `v1` has picked up another six and is on `B_D`. | `v0` finishes `A_X` at 2, repairs from X and arrives at 8. `v1` unloads at 3. Fleet distance 4.9 km, makespan 8, vehicle-minutes 11, final deficit zero. |

The last row is the shared mid-traversal repair example. The event itself performs zero stock operations. In all three rows, the trusted evidence is the original case, reference plan and replay. [Archive verification](research/algorithm-research.md#what-the-provider-benchmark-measures)

## Feasibility tests and lower bounds

Mass balance is necessary. It cannot certify that directed roads and the deadline permit all deliveries. Build an **optimistic graph** for a bound using every arc that could be available within the horizon and the lowest valid per-arc cost. For the closure-only archive, use the initial open graph. A bound based on a permanently blocked route is valid only when future reopening is ruled out. For traffic that can improve, use a proven lower travel time or omit that time bound.

An input with 150 scooters and 151 total target units violates the v2 schema's mass condition. A valid input can still become impossible to complete. In the provider's `test_unreachable_stop_keeps_load_and_marks_incomplete`, the van retains six scooters when both exits toward D are closed. The evaluator reports the remaining six-unit deficit and the unserved stop. In `test_arrival_after_period_deadline_is_invalid`, the detour requires eight minutes on a seven-minute horizon. Both conditions have observable witnesses. [Provider evaluator and test provenance](research/algorithm-research.md#what-the-provider-benchmark-measures)

Let $s_i=[a_i-g_i]_+$ and $r_j=[g_j-a_j]_+$. For distance or duration $w$, let $d^w_{ij}$ be the optimistic directed shortest-path cost. Compute a fractional transportation relaxation,

$$
W_w=\min_{f\ge0}\sum_{i,j}f_{ij}d^w_{ij},\qquad
\sum_j f_{ij}=s_i,\qquad \sum_i f_{ij}=r_j.
$$

Use only reachable donor–receiver pairs. If these supplies and demands cannot be matched even in the optimistic graph, full balance is impossible. The relaxation allows scooters to move without empty approaches, scheduling conflicts or individual van routes. With common maximum capacity $Q$ and $k=|K|$,

$$
D\ \ge\ W_{\rm km}/Q,\qquad C_{\max}\ \ge\ W_{\rm min}/(kQ).
$$

To see why, track carried scooter-km on every executed arc. Flow from net donors to receivers costs at least $W_{\rm km}$, even with handoffs or temporary storage. A van accrues at most $Q$ scooter-km per van-km. The analogous scooter-minute sum is at most $Q\sum_k t_k\le QkC_{\max}$. Another time bound is $\max_{i:a_i\ne g_i}\min_k d^{\rm min}(\mathrm{start}_k,v_i)$ because every initially imbalanced station must be visited. Use zero for an empty set. Take the maximum of valid bounds in the same units. Summing them can double-count travel.

At a repair epoch count cargo as supply at its van's next free anchor. For a residual distance bound, add the fixed prefix and committed traversal distance once, then solve the optimistic residual relaxation. Projecting each van to its anchor instantly gives a safe but weaker remaining-duration bound. A permanently isolated component with insufficient stock plus incoming committed cargo is a certificate. A makespan lower bound exceeding $H$ is a deadline certificate. A bound below $H$ establishes only a necessary condition.

**A tiny exact certificate.** In `edge_single_transfer`, only A has net supply, six units. D must gain all six, and both vans start empty. At least one of the original A scooters must travel to D, even if passed through another station. Its fastest possible A–D travel is 4 minutes and its shortest possible distance is 2 km. The executable single-van plan `A_X, X_D` attains both bounds and all terminal constraints. Its objective pair is therefore globally optimal for this case. With $Q=10$, the general fractional distance bound is only $6\times2/10=1.2$ km. The nine control answers in general attest to their specified routes.

For an exact **one-active-van, static-graph** oracle, enumerate states $(v,L,x_1,\ldots,x_{|S|})$. Branch on one road traversal or one legal integer net transfer at the current station. Retain the nondominated (km, elapsed minutes) labels for each state, removing duplicates, and prune labels past $H$. Positive travel times bound the number of traversals. Finite inventories and duplicate-label removal handle zero-time service cycles. Exhausting this search yields a distance optimum subject to the deadline for the stated subproblem. Certifying a multi-van or dynamic optimum additionally requires all van states, shared service ordering, and the same incident information and entry-time rules as the candidate.

For a verified plan of distance $D$ and a positive distance lower bound $B$, report the certified upper bound on relative excess $(D-B)/B$. When $B=0$, report the absolute interval $[B,D]$. Call a gap *exact* only when the optimum over the same instance and decision space is known. A permutation oracle that fixes the allocation tests the ordering layer only. [Problem hardness and reference methods](research/algorithm-research.md#why-the-fleet-problem-is-harder-than-a-path)
