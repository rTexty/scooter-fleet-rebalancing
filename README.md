# Switchyard

A scooter fleet dispatcher for Lower Manhattan. Plan van routes from surplus locations to shortages, then watch the vans pick up and deliver scooters on an OpenStreetMap road network.

**[Open the live demo](https://acceptable-respect-production.up.railway.app/)** · [Defense slides (PDF)](presentation/dispatch-2026/CoachБратаны.PDF)

[![Switchyard showing Truck 2 carrying ten scooters and its next stops in Lower Manhattan](docs/assets/dispatch.webp)](https://acceptable-respect-production.up.railway.app/)

## Try a road closure

1. In **Plan settings**, select **Downtown Manhattan**, **Daytime**, and **3 trucks**. Select **Start new plan**, then **Start routes**.
2. Pause near simulated minute **2.25**. Open **Trucks → Truck 2** to see its ten scooters and next stops.
3. Open **Roads**, search for **Liberty Street**, select it, then choose **Close street**. Resume playback and follow the detour. The truck keeps its cargo and finishes any road section it has already entered.

Use **Locations → Add on map** to place a pickup or drop-off point and preview where a van can stop. **Trucks → Change fleet size** supports 2–12 vans. The course presets use 2, 3, or 5 empty vans, each with room for ten scooters.

The hosted demo shares its simulation with other visitors. Run it locally for an independent session.

## Run locally

Requires **Python 3.10+** and a browser with **WebGL2**.

```bash
git clone https://github.com/rTexty/scooter-fleet-rebalancing.git
cd scooter-fleet-rebalancing
./start.sh
```

Open [localhost:8765](http://127.0.0.1:8765/). Set `PORT=8766` before `./start.sh` to use a different port. The road graph and simulator are bundled. The map background loads from OpenFreeMap.

<details>
<summary>Deploy on Railway</summary>

Use `./start.sh` as the start command, generate a public domain, and set the health check to `/health`. Railway supplies `PORT` and `RAILWAY_PUBLIC_DOMAIN`. If you set a target port for the domain, match it to `PORT`.

</details>

## Downtown benchmark

The daytime scenario starts with **180 scooters across 10 locations**. Three vans move **54 scooters** on a graph with **523 junctions and 898 directed road sections**.

| Run | Total fleet distance | Last delivery | Scooters left to move |
| --- | ---: | ---: | ---: |
| Economy, open roads | 19.11 km | 37.28 min | 0 |
| Live dispatch, open roads | 20.83 km | 19.13 min | 0 |
| Live dispatch, Liberty Street closed at 2.25 min | 21.25 km | 19.13 min | 0 |

In this scenario, live dispatch finished **18.15 minutes earlier** than the economy plan and drove **1.72 km farther**. Closing Liberty Street added **0.42 km** while the last delivery time stayed the same. Times are simulated. Demand and traffic come from scenario inputs, and loading takes zero simulated minutes.

Run the same experiment from the bundled graph without loading map tiles.

```bash
python3 presentation/dispatch-2026/downtown_replay.py
```

[Downtown event trace](presentation/dispatch-2026/evidence/downtown-defense.json) · [27 runs on the three geographic presets](presentation/dispatch-2026/evidence/manhattan-runs.csv) · [3,000 runs on the supplied course suite](benchmarks/results/common-v2.csv) · [Benchmark runner and route exports](benchmarks/README.md)

## How routes are planned

- **Greedy allocation** matches surplus and shortage locations and splits transfers to fit van capacity.
- **A*** finds legal paths on the directed graph using distance or traffic-adjusted time. **Hill climbing** revises assignments and stop order. In live dispatch, the search can spend up to 15% more distance than the economy plan to finish sooner without increasing unmet demand or lateness.
- The **simulator** records road traversal and service events. An **independent validator** replays them to check road access, scooter conservation, capacity, delivery times, and distance.

The map renders the Python simulator’s actual state. The [algorithm notes](docs/algorithm-design.md) explain the objectives and search limits. See the [API contract](docs/contracts.md) for request and trace formats.

## Verification

Run the Python and JavaScript checks from the repository root. The JavaScript tests require Node.js.

```bash
./scripts/test.sh
BACKEND_ROOT="$PWD" python3 -m unittest discover -s frontend/tests
node --test frontend/tests/*.test.mjs
```

[Browser test setup](frontend/map-demo/README.md#verification) · [Architecture](docs/architecture.md) · [Defense materials and speaker notes](presentation/README.md)

Built by **CoachБратаны** for Innopolis University’s Introduction to AI hackathon. Road data © OpenStreetMap contributors.
