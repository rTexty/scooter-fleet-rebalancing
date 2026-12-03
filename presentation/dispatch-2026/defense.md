# Switchyard defense

Use the [English PDF](Switchyard.PDF) for projection. The [PowerPoint](Switchyard.pptx) has editable text and speaker notes on every slide. Prepare two browser tabs and a terminal before the room opens. The slide numbers below refer to the 12-slide Lower Manhattan edition.

## Rehearse the ten minutes

| Time | Slide | What to say or do |
|---|---|---|
| 0:00–0:25 | 1 | “We have enough scooters in the city. We need them on the right streets before the next shift.” Identify the two van routes on the cover. |
| 0:25–1:05 | 2 | Broadway and Cedar have 18 spare and Church and Dey have ten. Three other stations need those 28 scooters. Two empty capacity-ten vans have to make multiple pickups. |
| 1:05–2:10 | 3 | Define legal service, A* and hill climbing. Trace one decision from a surplus through a directed road path to a recipient. Explain the ranking when distance and finish time disagree. |
| 2:10–4:35 | 4–6, live app | Run the geographic benchmark. Select the two-van morning case, start, pause and inspect a truck. Close a road on its remaining route, resume and show service history and final stock. Return to slide 5 for the executed stops and slide 6 for the controlled incident. |
| 4:35–5:15 | 7 | Open Locations. Change one pickup, preview its roadside approach, then cancel. Explain when the underlying inventory changes. |
| 5:15–6:20 | 8 | Read one pair aloud as kilometres and final-arrival minutes. All 27 runs reached their targets on time. Greedy can finish earlier on the morning case. |
| 6:20–7:15 | 9 | Compare means across the same 1,000 supplied cases. Hill saved 1.91 fleet-km per case on average, or 4.23%. Explain the single-seed limitation. |
| 7:15–8:10 | 10 | Use one concrete strength, the committed edge, and one limitation, synthetic service demand. Mention the basemap dependency. |
| 8:10–8:50 | 11 | Start future work with real pickup and return records. Propose held-out shortage as a testable business outcome. |
| 8:50–9:45 | 12 | Identify the authors of external components. Each student states their actual contribution and one decision they personally understand. Show the course repository link when confirmed. |
| 9:45–10:00 | Close | Leave the final slide visible for questions. |

## Run the live benchmark

From the repository root, start the geographic release.

    python3 frontend/map-demo/serve.py --backend . --port 58647

1. Open http://127.0.0.1:58647/ in a WebGL2-capable browser. In **Plan settings**, select the two-van Lower Manhattan plan and **Morning**, then **Start new plan**. The first card shows the starting stock imbalance.
2. Click **Start routes**, then **Pause** while the vans are moving. Under **Trucks**, select the first van to see its onboard stock and upcoming stops. The solid path records travel and the dashed path shows the remaining plan.
3. Pick an upcoming road on the map or open **Roads**, search a street name, and choose **Individual sections**. Uncheck **Include reverse direction** for a one-way intervention, then **Close section**. Reopen it from the same panel if desired. A late click can leave the chosen section behind the van. In that case select another upcoming section.
4. Resume at 4×. Open **Overview** on the stock summary and use **Trucks → Route history** for actual service. Check final stock and distance. Switch to slide 5 for a readable per-van ledger and to slide 6 for a matched open/closed comparison. The exact changed road, timing and magnitudes depend on when the presenter clicks.

To show the exact slide 6 experiment in a terminal, run:

    python3 presentation/dispatch-2026/replay.py

This executes both simulations on the installed planner with seed 11. At minute 0.25 it closes Church Street section 165, checks both vans’ positions and loads and replays all events independently. The final distances round to 4.01 and 4.90 km, makespans to 9.83 and 11.30 minutes. Solve latency varies between machines.

To rerun the 27-case geographic table, use:

    python3 -m benchmarks.runner --scenario-dir frontend/map-demo/scenarios --scenario manhattan_easy,manhattan_medium,manhattan_hard --algorithm greedy,hill,anneal --seed 11,23,47 --budget 60 --out artifacts/manhattan

The [complete geographic evidence](evidence/manhattan-route-sheets.zip) contains allocations, every truck's stops and road IDs, traversal and service times, solver traces and independent results.

## If the map tiles do not load

Start the local schematic dispatcher with `./start.sh`, open http://127.0.0.1:8765/, choose **Canal junction** and advance one minute. Close B → D, then continue. It uses the same planner under an offline scenario. Identify the change of scenario to the judges. The [recorded junction replay](../backup/junction.html) and slides 4–7 also open offline. A recording alone does not fulfil the live demonstration requirement.

## Five minutes of questions

| Likely question | Short answer |
|---|---|
| What exactly did hill climbing improve? | On the 1,000 supplied cases, mean fleet distance went from 45.23 to 43.32 km, with zero unmet demand and all runs on time. The 4.23% is the ratio of these two means. Customer revenue and availability were not measured. |
| Why use both greedy and A*? | Greedy reserves quantities and chooses transfers across vans. A* finds the directed street edges between consecutive stops. A feasible stop order alone does not establish a valid road path. |
| What if a van is halfway along the blocked street? | It completes the edge at the cost committed on entry. New entries are forbidden. The simulator preserves load, inventory and completed operations. Local path repair runs first when applicable, with global reassignment when needed. |
| Is shortest travel time the same as shortest distance? | No. Kilometres are fixed edge lengths. Minutes depend on the slot and congestion. The planner considers both path types and ranks fleet candidates by unmet demand, lateness, distance and makespan. |
| Does A* make the fleet solution optimal? | A consistent lower bound can certify the selected path for a fixed scalar cost and graph revision. The assignment and stop sequence remain a bounded heuristic search. |
| Can a validator pass an unsuccessful case? | Yes. A legal trace can leave shortages or finish late. The ten stress cases include two with 30 remaining and one complete but late. Validity, completion and deadline compliance are separate fields. |
| How are batteries and riders modelled? | Week 14 gives a 20–50 km / 40–75 min battery range and 10–12 min average rental. With automatic recharging assumed, the simulator represents aggregate station targets per period. Individual trips, batteries and dwell times are outside this model. |
| What came from someone else? | The external course suite and evaluator supplied cases and reference scoring. OSM supplies roads and buildings. MapLibre and deck.gl render them and OpenFreeMap supplies background tiles. The dispatch, simulation, point authoring and independent validator are in the project source. |
| What is the bonus claim? | The editable pickup locations, preview of a reachable roadside stop and independent incident replay are demonstrable extras. The class-wide benchmark was supplied externally. Adoption of our separate benchmark by other teams and any bonus award remain unconfirmed. |

Before the Moodle upload, the team must complete slide 12 with the confirmed roster and responsibilities, including inactivity where applicable, plus the required GitLab URL. Export the edited file with the registered team name as `TeamName.PDF`. The presentation cutoff is 3 December 2026 at 08:50 Innopolis time. Defenses start at 11:00.
