# Release acceptance

Local verification on 2 December 2026 in Innopolis time. The release ran from a fresh disk clone with no external Git remote, build step, downloaded maps, or application dependencies. Local source was cloned with git clone --no-local. The final product code is 25e1e18, and 4c2c84a adds presentation captures and test instrumentation. The external course archive is a separate optional input for the shared-suite comparison.

| Gate | Accepted evidence |
|---|---|
| G0 Discovery | All 13 brief pages aligned with printed slides 14–26. Course assignments and study guides, six comparable projects, interactive reference product and primary research are documented under docs/research. Instructor confirmation of the benchmark role is outstanding. |
| G1 Contracts | The directed v2 input/output schemas, authoritative clock, four target profiles, units, committed edge policy, math, worked example and algorithm selection are documented. |
| G2 Core | A* routing, greedy construction, hill climbing, seeded annealing, allocation, inventory tracking, service stops and deterministic execution all run through normal entry points. |
| G3 Integration | Real standalone server served 14 scenarios and the UI. A manual mid-edge closure preserved v0's six scooters and changed the final trip from 2 km / 4 minutes to 3.6 km / 6 minutes. |
| G4 Benchmarks | 27/27 original city trials were legal, complete and on time. All ten stress traces were legal. Two retained 30 missing scooters apiece and one finished late. All 3,000 shared-suite runs were legal, complete and on time with zero external mismatches. JSON schemas passed on 14 inputs and 37 full internal outputs. |
| G5 Quality | 184 Python tests passed on Python 3.15.2 and 3.14.4. Coverage.py measured 81% statement coverage across backend, benchmarks and scripts including release utilities. Twenty-one Node tests passed. Eleven controlled browser journeys and the integrated real-server journey passed, with zero JS page errors and zero external app resource requests. The adversarial suite includes 800 independent shortest-path oracle checks. |
| G6 Defense | English PDF rendered and inspected at 14 pages, 960 × 540 pt. Timed notes, Q&A, verified numerical claims, actual desktop/mobile images and a recorded offline incident demonstration accompany it. Actual student contributions, registered team name and GitLab URL remain open. |
| G7 Local release | The clean checkout started with ./start.sh and /health returned ok. Extracted standalone benchmark package replayed a real route without the product. Manifest hashes and ZIP CRCs passed. The external evidence archive contains 3,000 route sheets, 3,000 evaluator outputs and the two result tables. External submissions require the team. |

## Commands used for the [archived release](https://github.com/rTexty/scooter-fleet-rebalancing/tree/4c343a7)

    ./scripts/test.sh
    node --experimental-test-coverage --test frontend/tests/*.test.mjs
    python3 -m coverage run --source=backend,benchmarks,scripts -m unittest discover -s tests
    python3 -m coverage report
    node tests/defense-browser.cjs
    node frontend/tests/browser.mjs
    python3 -m benchmarks.generate --check

Frontend unit coverage was 90.76% of lines and 88.10% of branches across the three imported product modules and their fixture. The separate Chromium metric covered 93.48% of source offsets across six production modules, with 86.3–95.2% by module. Each navigation was sampled before the prior page was released. The controlled journeys use a test fixture. The defense-browser acceptance drove the real backend, inspected its state and validated the complete incident, export, isolation and mobile flow. The screenshots in presentation/backup come from the integrated service.

The supplied evaluator exports cannot represent a final edge ending at an ordinary junction when a van is stranded with cargo. That edge is retained by our trace. This applies to some incomplete custom inputs. The 3,000 completed common-suite samples show no such mismatch.
