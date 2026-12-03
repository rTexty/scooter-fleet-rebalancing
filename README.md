# Switchyard

A local dispatch simulator for redistributing 150–200 shared scooters across an urban road network. Run three search strategies on the same fleet, block roads while vans are moving, and replay every pickup, delivery and road traversal independently.

## Lower Manhattan fleet dispatcher

The current release uses the geographic map, editable pickup and drop-off locations, live van loads and a service ledger. Run it from the repository root with Python 3.10+ and a WebGL2-capable browser.

    python3 frontend/map-demo/serve.py --backend . --port 58647

Open **http://127.0.0.1:58647/**. The default Downtown plan covers 111 named streets, 523 junctions and 898 directed sections. Choose **Trucks → Change fleet size** to start a plan with 2–12 empty capacity-ten vans. The course presets retain their original 2, 3 and 5 vans. Use **Start routes**, select a truck to inspect its stops, or open **Roads** and search a street to close or reopen its sections together. Clicking the map edits an individual section. **Locations** lets you preview a change before applying it. OpenFreeMap supplies the online background tiles. The routing graph, stock, traffic scenarios and Python simulation are local.

The geographic dashboard focuses on dispatch. Compare algorithms with the benchmark runner:

    python3 -m benchmarks.runner --scenario-dir frontend/map-demo/scenarios --scenario manhattan_easy,manhattan_medium,manhattan_hard --algorithm greedy,hill,anneal --seed 11,23,47 --budget 60 --out artifacts/manhattan

## Classic offline dispatcher

Python 3.10 or later and a current browser are sufficient. From this checkout run:

    ./start.sh

Open **http://127.0.0.1:8765**. Set PORT to choose another port. The app serves its own street graph, scripts and map assets. The three cities are original schematic networks. No account, external map, database, build or API key is required. Each local server controls one shared simulation.

## Reproduce the classic junction demonstration

1. Open Operations and select **Canal junction**. The two capacity-ten vans start empty.
2. Click **Step** once. Van v0 holds six scooters and is halfway along AB. Select directed road B → D, leave both directions enabled, and click **Close road**.
3. Inspect the old and new plan, the load, and the measured replanning time. Continue to minute six. The van finishes AB, then takes BC and CD. It unloads once at campus.
4. The open-road control takes 2 km and 4 minutes. The closure run takes 3.6 km and 6 minutes. Open the vehicle ledger to inspect the actual services and paths.
5. The Benchmark tab runs fresh simulations alongside the live dispatch. Select scenarios, algorithms and seeds, then export the comparison. Change the period on an original city to compare target inventories and traffic.

The release default pairs A* road search with hill climbing over a feasible transfer plan. Greedy construction and seeded simulated annealing use the same graph, execution engine and independent validator.

## Evidence

| Material | Location |
|---|---|
| Current Downtown Manhattan defense | [PDF](presentation/dispatch-2026/Switchyard.PDF) · [editable PowerPoint with notes](presentation/dispatch-2026/Switchyard.pptx) · [timed demo and Q&A](presentation/dispatch-2026/defense.md) |
| Grading readiness | [Current audit against the Week 14 rubric](presentation/dispatch-2026/rubric.md) |
| Downtown release evidence | [Live dispatch trace and economy control](presentation/dispatch-2026/evidence/downtown-defense.json) · [9 economy-mode runs](benchmarks/results/manhattan-downtown.csv) · [economy route sheets](presentation/dispatch-2026/evidence/downtown-route-sheets.zip) · [rerun the Liberty Street closure and fleet-size experiment](presentation/dispatch-2026/downtown_replay.py) |
| Original geographic benchmarks | [27 runs](presentation/dispatch-2026/evidence/manhattan-runs.csv) · [complete route sheets](presentation/dispatch-2026/evidence/manhattan-route-sheets.zip) · [rerun the Church Street incident](presentation/dispatch-2026/replay.py) |
| Earlier schematic defense | [original slide deck](presentation/Switchyard.PDF) · [classic demonstration](presentation/defense.md) |
| Offline fallback | [recorded junction replay](presentation/backup/junction.html) · [integrated captures](presentation/backup/) |
| Original shareable benchmark | [standalone ZIP](benchmarks/switchyard-benchmarks.zip) · [schemas and instructions](benchmarks/README.md) |
| Local benchmark outputs | [27 matched city runs](benchmarks/results/base/summary.csv) · [10 stress cases](benchmarks/results/stress/summary.csv) |
| External cross-check | [3,000 results](benchmarks/results/common-v2.csv) · [all executed route exports and external evaluations](benchmarks/results/common-v2-evidence.zip) |
| Model and implementation | [math](docs/mathematical-model.md) · [search](docs/algorithm-design.md) · [architecture](docs/architecture.md) · [contracts](docs/contracts.md) |
| Research | [course evidence](docs/research/course-algorithm-compliance.md) · [literature](docs/research/algorithm-research.md) · [six-project comparison](docs/research/competitive-analysis.md) |
| Acceptance | [release checks](orchestration/GATES.md) · [adversarial tests](docs/qa-adversarial.md) · [rubric mapping](docs/requirements-traceability.md) |
| Submission | [official requirements](docs/requirements.md) · [deadlines, bonus inquiry and private GitLab handoff](docs/submission.md) |

## Reproduce the checks

    python3 -m unittest discover -s tests -v
    node --test frontend/tests/*.test.mjs
    python3 -m benchmarks.generate --check
    python3 -m benchmarks.runner --suite base --algorithm greedy,hill,anneal --seed 11,23,47 --budget 60 --out artifacts/base
    python3 -m benchmarks.runner --suite stress --algorithm hill --seed 11 --out artifacts/stress
    python3 -m benchmarks.runner --zip artifacts/switchyard-benchmarks.zip --package-only

The optional common-suite run requires the course-provided archive. Supply its local path. This generates fresh independent results with explicit executed roads.

    python3 scripts/common_benchmark.py --zip /path/to/benchmarks_v2.zip --all --seeds 0 --budget 60 --out artifacts/common

Browser QA and PDF regeneration use Node and Playwright with Chromium. Install Playwright for those tools, then install its Chromium with npx playwright install chromium, or specify an installed Chromium executable. Start a fresh dispatcher before running the browser check.

    CHROMIUM=/path/to/chromium node tests/defense-browser.cjs
    python3 scripts/defense_replay.py
    python3 presentation/build.py --browser /path/to/chromium

The commands above regenerate the earlier schematic defense. For the current Downtown defense, enter the verified team name, contributions and course GitLab URL on slide 12 of the [editable deck](presentation/dispatch-2026/Switchyard.pptx), then export it as `TeamName.PDF`. The checked-in PDF and backup replay open directly.

## Limits

Slot targets are inputs, and service takes zero simulated minutes. Automatic charging follows the brief. The model omits individual rental trajectories, dwell queues and demand forecasting. An occupied edge finishes at entry-time cost. A heuristic can miss a better schedule. The simulator reports unserved inventory and lateness separately from trace legality. For stranded vans, the execution ledger preserves costs through the last junction even when the external service-stop format cannot encode that junction.
