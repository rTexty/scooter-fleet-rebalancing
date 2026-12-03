# Switchyard Downtown defense

The [hosted prototype](https://acceptable-respect-production.up.railway.app/) is linked on slides 3 and 12. Slide 3 also provides a QR code.

Use the [PDF for projection](CoachБратаны.PDF) and the [editable PowerPoint with speaker notes](CoachБратаны.pptx). Twelve slides make up the ten-minute defense. Slides 13–15 provide the complete Downtown service ledger and supporting results for questions.

## Timed rehearsal

| Time | Slide | Presenter cue |
|---|---|---|
| 0:00–0:25 | 1 | Show Downtown Manhattan. Ask how an operator can serve six shortage locations with three vans and changing street access. |
| 0:25–1:05 | 2 | Explain 180 scooters, ten locations and 54 scooters to move. Cedar / Greenwich starts with 28 and needs only 14. Greenwich / Jay needs 14 more. |
| 1:05–2:30 | 3 and live map | Show the QR code. Start Downtown with three trucks. Pause around minute 2.25 and inspect Truck 2, its ten scooters and its next stop at South Street. Open Roads and search Liberty Street. |
| 2:30–3:25 | 4 | Greedy construction reserves a feasible transfer. A* finds a directed road path. Start with the distance-first plan. The live dispatcher searches for an earlier last delivery within 15% extra fleet distance while protecting unmet demand and lateness. |
| 3:25–4:10 | 5 | Follow Van 02’s first load from Cedar / Greenwich. Seven go to South Street and three to Peck Slip. Vans 01, 02 and 03 deliver 14, 20 and 20. Compare the matched economy result of 19.11 km and 37.28 min with live dispatch at 20.83 km and 19.13 min. |
| 4:10–5:40 | 6 and live map | Close Liberty Street and resume. Show the cargo and changed route. The slide uses exactly minute 2.25. With the closure the fleet travels 21.25 km. Van 03 still finishes last at 19.13 minutes. All targets are met. |
| 5:40–6:25 | 7 | Open Trucks, then Change fleet size. The four measured fleet sizes all served the same demand. Six of the twelve available vans served in the fastest run, which finished at 9.88 minutes. All five served in the five-van run, finishing at 11.74 minutes. Keep the 12-truck option as a draft during the live benchmark. |
| 6:25–7:25 | 8 | Compare the recorded distance-first results for nine Downtown runs and 3,000 externally evaluated runs. These tables use economy mode. Hill climbing saves kilometres in both comparisons. Its Downtown finish takes longer than greedy. |
| 7:25–8:10 | 9 | In Locations choose Add on map, tap the desired spot, inspect the roadside stop and cancel. Explain the separate two-point test that collected and delivered eight scooters. |
| 8:10–8:55 | 10 | Give one strength judges saw, preservation of a moving van's load, and one limitation, synthetic demand and traffic. |
| 8:55–9:25 | 11 | Propose measuring actual time at the curb and comparing simulated finish times with driver logs. |
| 9:25–10:00 | 12 | Credit the authors of the shared course evaluator and data, then state each person's verified contribution. Open the source repository if judges request it. |

## Development roles

| Team member | Role | Project area |
|---|---|---|
| Kamil Akhmadiev | Backend Developer | Dispatch API and simulation state |
| Artem Tiglev | Frontend Developer | Interactive map and location editor |
| Danil Lebedev | Algorithm Developer | Fleet allocation and route search |
| Pavel Romanov | Simulation Developer | Van movements and road closures |
| Daniil Vishnevskii | QA Engineer | Benchmarks and route validation |

For the handoff, Artem can show the map on slides 3 and 9. Kamil can trace a request into the backend, Danil can explain the optimizer, Pavel can walk through the street closure, and Daniil can interpret the results. For an individual contribution question, give one example you personally worked on.

## Live benchmark and fallback

Use the hosted prototype for audience access. For the timed closure, start the current checkout on an available port and open <http://127.0.0.1:58649/>. This keeps the demo independent of audience changes to the hosted simulation.

```sh
python3 frontend/map-demo/serve.py --backend . --port 58649
```

1. In **Plan settings**, select **Downtown Manhattan**, **Daytime**, **3 trucks** and choose **Start new plan**. The initial imbalance is 54 scooters. The planner uses seed 202 and a budget of up to 60 neighbour evaluations for each hill-climbing pass. Check that the preview assigns 6, 6 and 7 service stops to the three trucks.
2. At 1× choose **Start routes**. Pause about 2¼ simulated minutes after dispatch, after Truck 2’s first pickup. Under **Trucks**, inspect Truck 2 and its ten scooters. In **Roads**, search for **Liberty Street**, choose that street and press **Close street** to close all seven directed sections. **Individual sections** is for a narrower intervention.
3. Resume at 4×. Inspect **Overview** and **Trucks → Route history** for final stock, kilometres and service operations. You can reopen the street through **Roads**. If the van has already passed it, use the exact replay below to demonstrate the matched experiment. Use the waiting time to explain slides 4 and 5.
4. **Trucks → Change fleet size** previews a new fleet. **Start new plan** clears the current run. **Locations → Cancel** discards location edits. Demonstrate extensions after recording or showing the benchmark outcome.

For an offline, deterministic replay of the exact slides 5–7 experiment on the same geographic road graph:

```sh
python3 presentation/dispatch-2026/downtown_replay.py
```

The command runs the live and economy controls, four live fleet sizes and the matched street closure. It verifies the event prefix, every vehicle’s position and load, Van 02’s next leg, the absence of new entries into the closed street and the independently replayed totals. The [saved evidence](evidence/downtown-defense.json) contains the open-road event log, before-and-after paths and fleet totals. The illustrated map on slide 6 remains available offline. The in-room defense still requires a working demonstration.

## Five-minute Q&A

| Question | Answer |
|---|---|
| What does the dispatcher buy with 1.72 extra km? | On this Downtown case it moves the last delivery forward by 18.15 min. The economy run serves with two vans. Live dispatch uses three. It checks a mileage ceiling of 115% of the economy plan for the same decision and protects unmet demand and lateness. |
| Would the operator need twelve vans? | Six of twelve available vans served in the quickest tested run. Adding vans also changes the available starts. The experiment cannot establish how many vans a real operator should buy. |
| What does the optimizer protect during a closure? | Actual inventory, already executed services, load and motion on the entered edge. The future leg to South Street changes from 14 to 21 directed sections. Subsequent entries into Liberty Street are forbidden. Van 03 still sets the fleet finish time. |
| Can we see every road, operation and time? | Slides 13–14 show all 19 service operations for the main case. The [live trace](evidence/downtown-defense.json) records each edge for the main case. The [Downtown ZIP](evidence/downtown-route-sheets.zip) contains per-van allocations, timed edge records and validator outputs for all nine economy-mode tournament runs. It can be opened locally if GitHub access is unavailable in the room. |
| What does 4.23% mean? | On the same 1,000 supplied cases, mean fleet kilometres went from 45.22755 to 43.31655. Their relative difference rounds to 4.23%. The comparison used one seed and does not measure revenue or availability in the field. |
| Is the whole fleet solution optimal? | A* searches a fixed weighted path problem between stops. Bounded hill climbing and annealing search allocation and stop choices. They give no proof of a globally optimal fleet schedule. |
| What are the course assumptions? | The three original presets use 150, 180 and 200 scooters and 2, 3 and 5 initially empty vans of capacity ten. Four demand windows are available. The model assumes automatic charging and represents rentals through aggregate targets. |
| What is the bonus claim? | The location editor computes a legal roadside stop and previews a balanced transfer before applying it. Flexible fleet sizing adds a measurable second example. The shared course benchmark and evaluator were supplied externally. |

Team CoachБратаны uses GitHub. Slide 12 contains the five team members, their development roles and the repository link. The Week 14 brief specifies GitLab, so acceptance of GitHub is a course decision. One member submits `CoachБратаны.PDF` to Moodle by 3 December 2026 at 08:50 Innopolis time. Defenses begin at 11:00.
