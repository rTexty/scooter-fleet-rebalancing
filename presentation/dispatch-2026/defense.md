# Switchyard Downtown defense

Use the [PDF for projection](Switchyard.PDF) and the [editable PowerPoint with speaker notes](Switchyard.pptx). Twelve slides make up the ten-minute defense. Slides 13–15 provide the complete Downtown service ledger and supporting results for questions.

## Timed rehearsal

| Time | Slide | Presenter cue |
|---|---|---|
| 0:00–0:25 | 1 | Show Downtown Manhattan. Ask how an operator can serve six shortage locations with three vans and changing street access. |
| 0:25–1:05 | 2 | Explain 180 scooters, ten locations and 54 scooters to move. Cedar / Greenwich starts with 28 and needs only 14. Greenwich / Jay needs 14 more. |
| 1:05–2:30 | 3 and live map | Use the current dispatcher. Start Downtown with three trucks. Pause early and inspect Truck 1, an upcoming stop and its load. Open Roads and search Liberty Street. |
| 2:30–3:25 | 4 | Greedy construction reserves a feasible transfer. A* finds a directed road path. Hill climbing adjusts transfers and keeps an improving plan under the stated priorities. |
| 3:25–4:10 | 5 | Trace Van 01's first ten scooters: seven to South Street and three to Peck Slip. Across the run it delivered 40. Van 02 delivered 14 and Van 03 stayed at its start. |
| 4:10–5:40 | 6 and live map | Close Liberty Street and resume. Show the cargo and changed route. The slide uses exactly minute 0.25. Its independent replay produces 19.53 km and 38.40 minutes, with all targets met. |
| 5:40–6:25 | 7 | Open Trucks, then Change fleet size. The four measured fleet sizes all served the same demand. Five finished earliest in this experiment. Keep the 12-truck option as a draft during the live benchmark. |
| 6:25–7:25 | 8 | Distinguish the nine Downtown runs from 3,000 externally evaluated runs. Hill climbing saves kilometres in both comparisons. Its Downtown finish takes longer than greedy. |
| 7:25–8:10 | 9 | In Locations edit a pickup, preview its road access, then cancel. Explain the separate two-point test that collected and delivered eight scooters. |
| 8:10–8:55 | 10 | Give one strength judges saw, preservation of a moving van's load, and one limitation, synthetic demand and traffic. |
| 8:55–9:25 | 11 | Propose measuring actual time at the curb and comparing simulated finish times with driver logs. |
| 9:25–10:00 | 12 | Credit the authors of the shared course evaluator and data, then state each person's verified contribution. Open the source repository if judges request it. |

## Live benchmark and fallback

Start the current checkout on an available port. On the demonstration Mac the Downtown release is available at <http://127.0.0.1:58648/>. A local address works on the machine running the command.

```sh
python3 frontend/map-demo/serve.py --backend . --port 58648
```

1. In **Plan settings**, select **Downtown Manhattan**, **Daytime**, **3 trucks** and choose **Start new plan**. The initial imbalance is 54 scooters. The hill-climbing planner uses the scenario's seed 202 and the normal 60-candidate budget.
2. At 1× choose **Start routes**. Pause after the first clock update. Under **Trucks**, inspect Truck 1. In **Roads**, search for **Liberty Street**, choose that street and press **Close street** to close all seven directed sections. **Individual sections** is for a narrower intervention.
3. Resume at 4×. Inspect **Overview** and **Trucks → Route history** for final stock, kilometres and service operations. You can reopen the street through **Roads**. If the van has already passed it, use the exact replay below to demonstrate the matched experiment. Use the waiting time to explain slides 4 and 5.
4. **Trucks → Change fleet size** previews a new fleet. **Start new plan** clears the current run. **Locations → Cancel** discards location edits. Demonstrate extensions after recording or showing the benchmark outcome.

For an offline, deterministic replay of the exact slides 5–7 experiment on the same geographic road graph:

```sh
python3 presentation/dispatch-2026/downtown_replay.py
```

The command computes both runs and verifies the event prefix, every vehicle's position and load, the first truck's next leg, the absence of new entries into the closed street and the independently replayed totals. The [saved evidence](evidence/downtown-defense.json) contains both before-and-after paths. The illustrated map on slide 6 remains available offline. The classic dispatcher launched by `./start.sh` also provides an interactive offline demonstration on a separate schematic graph. The in-room defense still requires a working demonstration.

## Five-minute Q&A

| Question | Answer |
|---|---|
| Why can two vehicles do all the work when the operator supplied three? | The heuristic ranks completed on-time plans by fleet kilometres before makespan. The trace shows two vans with services and one idle. There is no requirement to force everyone to drive. |
| Why do twelve vans take longer than five? | Fleet size changes available starts and the bounded search's assignments. One matched scenario cannot establish a universally best fleet size. Fleet km and finish time for all four tested configurations appear on slide 7. |
| What does the optimizer protect during a closure? | Actual inventory, already executed services, load and motion on the entered edge. The future leg to South Street changes from 14 to 21 directed sections. Subsequent entries into Liberty Street are forbidden. |
| Can we see every road, operation and time? | Slides 13–14 show all 19 service operations for the main case. The [Downtown ZIP](evidence/downtown-route-sheets.zip) contains per-van allocations, routes, timed edge records and validator outputs for all nine tournament runs. It can be opened locally if GitHub access is unavailable in the room. |
| What does 4.23% mean? | On the same 1,000 supplied cases, mean fleet kilometres went from 45.22755 to 43.31655. Their relative difference rounds to 4.23%. The comparison used one seed and does not measure revenue or availability in the field. |
| Is the whole fleet solution optimal? | A* searches a fixed weighted path problem between stops. Bounded hill climbing and annealing search allocation and stop choices. They give no proof of a globally optimal fleet schedule. |
| What are the course assumptions? | The three original presets use 150, 180 and 200 scooters and 2, 3 and 5 initially empty vans of capacity ten. Four demand windows are available. The model assumes automatic charging and represents rentals through aggregate targets. |
| What is the bonus claim? | The location editor computes a legal roadside stop and previews a balanced transfer before applying it. Flexible fleet sizing adds a measurable second example. The shared course benchmark and evaluator were supplied externally. |

Before submission, confirm the registered team name, names and actual responsibilities on slide 12. The deck links to the verified private GitHub repository at the owner's request. Week 14 also asks for the course GitLab link inside the PDF. One member submits `TeamName.PDF` to Moodle by 3 December 2026 at 08:50 Innopolis time. Defenses begin at 11:00.
