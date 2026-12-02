# Ten-minute defense
The presentation is in English. Use a single laptop on loopback. Keep the backup HTML and screenshots open locally and preload the app with the Canal junction scenario. Each student should be ready to explain what they personally verified. Replace the contribution slide only with confirmed information. The presentation ends at 10:00; questions have a separate five-minute slot.

| Time | Slide / speaker cue | Evidence to show |
|---|---|---|
| 0:00–0:35 | Switchyard. Six scooters must reach campus before the next demand period. What happens when the direct road closes after pickup? | Cover and fleet diagram |
| 0:35–1:20 | Explain current versus target, morning versus evening, initially empty capacity-ten vans. | One station and one van |
| 1:20–2:10 | Define distance, traffic time, conservation and deadline. Contrast one long van route with parallel work. | Mathematical model |
| 2:10–3:20 | Build a split-transfer seed. Describe one real neighborhood move, why it is feasible and why only the best incumbent is returned. | Algorithms and inspector |
| 3:20–4:00 | Trace one command from map to engine and back. The independent replay can reject a solver output. | Architecture |
| 4:00–6:20 | Open Operations. Choose Canal junction and reset. Highlight v0. Step until AB is occupied with six onboard. Pause and click BD, then block both directions. Inspect old and new plan, measured latency and the executing AB traversal. Resume or step to finish. | Actual simulator. If projection fails, open backup/junction.html, explicitly identify the recorded run and show the actual event ledger |
| 6:20–7:35 | Show one identical-seed tournament. Report valid, complete, on-time first. Read fleet kilometres and last-van time separately. Explain the scope of any average. | Benchmark view and result slide |
| 7:35–8:15 | Describe the application's contribution versus the external benchmark, whose explicit-edge mode checks our chosen roads. | Benchmark methodology, source credit |
| 8:15–9:05 | Strength: intermediate operations can be audited. Limitation: targets and instantaneous service simplify the real operation. Explain lack of global optimality. | Pros and cons |
| 9:05–9:35 | Future experiment: measure loading times, then compare lateness and distance under demand uncertainty. | Future work |
| 9:35–10:00 | Credit verified student contributions, course materials and external artifacts. Show private GitLab link to authorized judges. | Responsibilities and repository slide |

## Five-minute questions
- **What proves the scooters did not teleport?** An independent replay starts with the original inventory. It checks each van's edge entry, matching exit at the admissible time and service at the station's node. Every drop must come from its current load.
- **How can the fastest trip be longer?** A detour can travel more kilometres on uncongested streets. Each directed edge carries a distance and four period times. A single scalar cannot serve as both units.
- **What if the closure happens while the van is already on that road?** Entry locks its travel time. The van finishes the occupied edge. New entries obey the closure; repair starts at the next junction.
- **Why not restart the scenario?** A restart would restore pickups already completed and change the vehicle's position. Only prospective work can change. Demonstrate using the committed service ID and six scooters on board.
- **Can you prove optimality?** For the open Canal junction case, six units must move from A to D. Every such trip uses at least 2 km, and one empty van starts at A. The 2 km solution attains this bound. This proof applies only to that case.
- **What if the optimizer fails?** Distinguish invalid traces, unserved demand, fully served but late, and complete before deadline. A bounded heuristic failing to find a plan is not a proof of mathematical infeasibility.
- **Why independent validation?** Reusing planner-observed metrics could repeat its accounting error. The validator reads the scenario and ledger; the supplied external evaluator additionally consumes explicit routes.
- **Which AI methods are from the course?** Point to Assignment 1 for A* and the midterm recap for hill climbing and simulated annealing. Greedy supplies an initial plan. Explain the actual neighborhood and search budget from algorithm-design.md.
- **What does the bonus demonstrate?** We can export original robustness scenarios, quantify event latency, and show route changes from actual state. The supplied v2 suite is external and the common-benchmark bonus depends on instructor confirmation.
- **What happens to battery charge?** The brief assigns charging to the operator automatically. Slot targets abstract rental flows; battery wear, charging queues and individual rider trajectories fall outside this simulation.


**Measured figures for slides 8–10.** On the supplied 1,000 cases, all three strategies completed every case on time. Mean kilometres / makespan minutes were greedy 45.23 / 70.91, hill 43.32 / 54.70 and annealing 44.54 / 68.50. On the original 27 runs hill also had the lowest mean distance, but greedy had the earliest mean finish. For slide 7 show the load and edge progress before applying the closure. For slide 14, show only confirmed human roles and the team's actual source link.
