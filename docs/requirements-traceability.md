# Defense traceability

The [Downtown grading matrix](../presentation/dispatch-2026/rubric.md) records the points, evidence and open requirements for the current defense.

| Grading criterion | Points | Where the judges can see it |
|---|---:|---|
| Prototype and benchmarks | 3 | Slides 2–7 and the live Liberty Street closure. Slide 8 compares strategies. Slides 13–15 provide the route sheets and original course-size runs. |
| Methodology | 2 | Slides 4–5 explain allocation, A* and hill climbing. Slide 8 compares fleet distance and time to the last delivery in economy mode. |
| Individual contribution | 2 | Slide 12 lists all five members of CoachБратаны and their development roles and areas of responsibility. Each member supplies their actual individual contribution. |
| Presentation quality | 1 | Slides 1–12, speaker notes and the [ten-minute demo script](../presentation/dispatch-2026/defense.md). |
| Pros and cons | 1 | Slide 10 covers auditability, closures, simulated demand and search limits. |
| Future work | 1 | Slide 11 proposes tests using field demand, loading times and matched fleet starting positions. |
| Extra functionality | +1 | Slides 7 and 9 demonstrate fleet sizing and pickup-location editing. The judges decide the bonus. |

| Brief requirement | Implementation or acceptance check |
|---|---|
| Weekday flows and four slots | Per-slot target inventories and directed edge travel times, selectable slot, simulator snapshots |
| 150–200 scooters, 2–5 initially empty vans of capacity ten | Easy/medium/hard cases and validated input reports |
| Split pickups, drops and capacity | Solver reservations and independent trace replays |
| Allocation and route sheets for each van | Explicit stop IDs, quantities, directed graph edges, timing and executed/planned view |
| Real-time road closure and repair | Liberty Street closes with ten scooters onboard. The Downtown replay checks the loaded van’s position, both paths and every subsequent road entry. |
| Fleet kilometres and last arrival | Independent validator, external evaluator and results table |
| Access to source and attribution | Slide 12 links GitHub and credits shared work. The team uses GitHub. The brief specifies GitLab. |
| Submission/deadline/attendance | [Official requirements](requirements.md) and [submission instructions](submission.md) |
