# Defense traceability

The [Lower Manhattan release audit](../presentation/dispatch-2026/rubric.md) maps the current 12-slide defense and three appendix slides to every grading criterion and verifies the redesigned geographic application. The mapping below accompanies the earlier schematic release.
The target is 10 base points plus one possible bonus. Judges determine the actual grade. Printed page references are the original page numbers in Week 14.

| Grade item | Evidence location | Live or slide evidence |
|---|---|---|
| Prototype and benchmark (3) | backend/simulation.py, benchmarks/runner.py, benchmarks/validator.py, external v2 adapter | Operations map, manual junction closure, Benchmark view, executed ledger in presentation/backup |
| Methodology (2) | docs/mathematical-model.md, docs/algorithm-design.md, docs/research/course-algorithm-compliance.md | Mathematical objectives, fleet search, event pipeline and Q&A |
| Individual contribution (2) | Verified member entries in the private team input | Responsibilities slide must be confirmed by each member before submission |
| Presentation quality (1) | English PDF and defense.md | Ten-minute talk, figures backed by original traces, recorded fallback |
| Pros and cons (1) | docs/algorithm-design.md, presentation/defense.md | Strengths and limitations slide |
| Future work (1) | presentation/defense.md | Recorded service times and within-period demand experiment |
| Related extra (up to 1) | benchmarks/schemas/, stress cases, independent validator, comparative benchmark view | Open-road versus incident comparison, reproducible challenge pack. Official selection unconfirmed |

| Brief requirement | Implementation or acceptance check |
|---|---|
| Weekday flows and four slots | Per-slot target inventories and directed edge travel times, selectable slot, simulator snapshots |
| 150–200 scooters, 2–5 initially empty vans of capacity ten | Easy/medium/hard cases and validated input reports |
| Split pickups, drops and capacity | Solver reservations and independent trace replays |
| Allocation and route sheets for each van | Explicit stop IDs, quantities, directed graph edges, timing and executed/planned view |
| Real-time road closure and repair | Mid-edge, at-junction, reopen and inaccessible cases; six-scooter browser acceptance test |
| Fleet kilometres and last arrival | Independent validator, external evaluator and results table |
| Access to source and attribution | Last slides, external v2 guide and licenses in research analysis |
| Submission/deadline/attendance | docs/requirements.md and operator release instructions |


## English defense slide numbers

| Slide | Evidence |
|---|---|
| 1–3 | Motivation, inventory and objective, capacity and units |
| 4–5 | Methods and integrated architecture |
| 6–7 | Actual application and moving-vehicle closure |
| 8–10 | Original tournament and independent 1,000-case cross-check |
| 11–12 | Pros, cons and future experiments |
| 13 | Extra functionality, origin of external work and bonus status |
| 14 | Human contributions and GitLab URL await owner confirmation |
