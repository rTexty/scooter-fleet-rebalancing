# Switchyard

Switchyard plans van routes to move shared scooters from surplus locations to shortages. In the Downtown Manhattan daytime simulation, three vans deliver 54 scooters in 19.13 minutes. The economy plan finishes in 37.28 minutes and uses 1.72 fewer fleet kilometres.

**Hackathon defense** · [Open the 15-slide PDF](presentation/dispatch-2026/CoachБратаны.PDF) · [Edit the same slides in PowerPoint](presentation/dispatch-2026/CoachБратаны.pptx) · [Timed demo and Q&A](presentation/dispatch-2026/defense.md)

## Lower Manhattan fleet dispatcher

The current release uses the geographic map, editable pickup and drop-off locations, live van loads and a service ledger. Run it from the repository root with Python 3.10+ and a WebGL2-capable browser.

    ./start.sh

Open **http://127.0.0.1:8765/**. Set `PORT` to choose another port. The default Downtown plan covers 111 named streets, 523 junctions and 898 directed sections. Choose **Trucks → Change fleet size** to start a plan with 2–12 empty capacity-ten vans. The course presets retain their original 2, 3 and 5 vans. Use **Start routes**, select a truck to inspect its stops, or open **Roads** and search a street to close or reopen its sections together. Clicking the map edits an individual section. **Locations → Add on map** lets you click or tap the exact place for a new scooter location. You can preview its roadside stop before applying it. OpenFreeMap supplies the online background tiles. The routing graph, stock, traffic scenarios and Python simulation are local.

The geographic dashboard focuses on dispatch. Compare algorithms with the benchmark runner:

    python3 -m benchmarks.runner --scenario-dir frontend/map-demo/scenarios --scenario manhattan_easy,manhattan_medium,manhattan_hard --algorithm greedy,hill,anneal --seed 11,23,47 --budget 60 --out artifacts/manhattan

## Project folders

| Folder | Purpose |
|---|---|
| `frontend/map-demo/` | Main Manhattan dispatcher, road data, map controls and location editor. |
| `frontend/classic/` | Optional offline interface for the schematic course scenarios. |
| `frontend/examples/taxi/` | Original third-party rendering example with its sample data and licenses. |
| `backend/` | The routing, allocation and simulation engine used by both interfaces. |
| `benchmarks/` | Reproducible scenarios, the independent validator and measured results. |
| `presentation/`, `docs/` | The team’s defense, evidence and technical documentation. |
| `tests/`, `frontend/tests/`, `scripts/` | Automated checks and reproduction commands. |
| `orchestration/` | Development decisions and task records. |

## Classic offline dispatcher

Python 3.10 or later and a current browser are sufficient. From this checkout run:

    ./start.sh --classic

Open **http://127.0.0.1:8765**. Set PORT to choose another port. The app serves its own street graph, scripts and map assets. The three cities are original schematic networks. No account, external map, database, build or API key is required. Each local server controls one shared simulation.

### Reproduce the classic junction demonstration

1. Open Operations and select **Canal junction**. The two capacity-ten vans start empty.
2. Click **Step** once. Van v0 holds six scooters and is halfway along AB. Select directed road B → D, leave both directions enabled, and click **Close road**.
3. Inspect the old and new plan, the load, and the measured replanning time. Continue to minute six. The van finishes AB, then takes BC and CD. It unloads once at campus.
4. The open-road control takes 2 km and 4 minutes. The closure run takes 3.6 km and 6 minutes. Open the vehicle ledger to inspect the actual services and paths.
5. The Benchmark tab runs fresh simulations alongside the live dispatch. Select scenarios, algorithms and seeds, then export the comparison. Change the period on an original city to compare target inventories and traffic.

The release default pairs A* road search with hill climbing over a feasible transfer plan. Greedy construction and seeded simulated annealing use the same graph, execution engine and independent validator.

## Evidence

| Material | Location |
|---|---|
| Grading readiness | [Current audit against the Week 14 rubric](presentation/dispatch-2026/rubric.md) |
| Downtown release evidence | [Live dispatch trace and economy control](presentation/dispatch-2026/evidence/downtown-defense.json) · [9 economy-mode runs](benchmarks/results/manhattan-downtown.csv) · [economy route sheets](presentation/dispatch-2026/evidence/downtown-route-sheets.zip) · [rerun the Liberty Street closure and fleet-size experiment](presentation/dispatch-2026/downtown_replay.py) |
| Original geographic benchmarks | [27 runs](presentation/dispatch-2026/evidence/manhattan-runs.csv) · [complete route sheets](presentation/dispatch-2026/evidence/manhattan-route-sheets.zip) · [rerun the Church Street incident](presentation/dispatch-2026/replay.py) |
| Offline fallback | [recorded junction replay](presentation/backup/junction.html) · [integrated captures](presentation/backup/) |
| Original shareable benchmark | [standalone ZIP](benchmarks/switchyard-benchmarks.zip) · [schemas and instructions](benchmarks/README.md) |
| Local benchmark outputs | [27 matched city runs](benchmarks/results/base/summary.csv) · [10 stress cases](benchmarks/results/stress/summary.csv) |
| External cross-check | [3,000 results](benchmarks/results/common-v2.csv) · [all executed route exports and external evaluations](benchmarks/results/common-v2-evidence.zip) |
| Model and implementation | [math](docs/mathematical-model.md) · [search](docs/algorithm-design.md) · [architecture](docs/architecture.md) · [contracts](docs/contracts.md) |
| Research | [course evidence](docs/research/course-algorithm-compliance.md) · [literature](docs/research/algorithm-research.md) · [six-project comparison](docs/research/competitive-analysis.md) |
| Acceptance | [release checks](orchestration/GATES.md) · [adversarial tests](docs/qa-adversarial.md) · [rubric mapping](docs/requirements-traceability.md) |
| Submission | [official requirements](docs/requirements.md) · [deadlines, bonus inquiry and source access](docs/submission.md) |

## Reproduce the checks

    python3 -m unittest discover -s tests -v
    node --test frontend/tests/*.test.mjs
    python3 -m benchmarks.generate --check
    python3 -m benchmarks.runner --suite base --algorithm greedy,hill,anneal --seed 11,23,47 --budget 60 --out artifacts/base
    python3 -m benchmarks.runner --suite stress --algorithm hill --seed 11 --out artifacts/stress
    python3 -m benchmarks.runner --zip artifacts/switchyard-benchmarks.zip --package-only

The optional common-suite run requires the course-provided archive. Supply its local path. This generates fresh independent results with explicit executed roads.

    python3 scripts/common_benchmark.py --zip /path/to/benchmarks_v2.zip --all --seeds 0 --budget 60 --out artifacts/common

For the geographic defense, reproduce the open-road run and the Liberty Street closure locally.

    python3 presentation/dispatch-2026/downtown_replay.py

For the classic offline fallback, run the browser check with Playwright and an installed Chromium, then regenerate the recorded junction replay.

    CHROMIUM=/path/to/chromium node tests/defense-browser.cjs
    python3 scripts/defense_replay.py

The PDF is named for team CoachБратаны. Slide 12 lists the five presenters, their assigned defense topics and the GitHub source link. Confirm each member’s actual contribution for grading. [Submission details](docs/submission.md)

## Limits

Slot targets are inputs, and service takes zero simulated minutes. Automatic charging follows the brief. The model omits individual rental trajectories, dwell queues and demand forecasting. An occupied edge finishes at entry-time cost. A heuristic can miss a better schedule. The simulator reports unserved inventory and lateness separately from trace legality. For stranded vans, the execution ledger preserves costs through the last junction even when the external service-stop format cannot encode that junction.
