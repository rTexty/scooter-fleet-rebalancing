# Switchyard benchmark corpus and runner

This directory contains the team's original `benchmarks_v2` benchmark corpus and
the batch evidence runner.  The scenarios are hand-designed schematic urban
networks, generated deterministically by `benchmarks/generate.py`.  They are not
copied from the supplied third-party zip, OpenStreetMap, or any other external
benchmark or map data.

All routing distances are kilometres and all elapsed times are minutes from the
start of the scenario period.  Every truck has capacity 10 and starts empty.
Every edge carries separate travel-minute weights for `morning`, `daytime`,
`evening`, and `night`; those weights encode seeded period-specific traffic and
flow differences.  Scooter stock is conserved: initial station inventory plus
initial truck loads equals the sum of station targets.

## Corpus

### Urban networks

| scenario | period | nodes | stations | trucks | stock | purpose |
|---|---:|---:|---:|---:|---:|---|
| `easy_mill_district_morning` | morning | 16 | 7 | 2 | 150 | compact mill/canal district, moderate commute redistribution |
| `medium_canal_bend_daytime` | daytime | 30 | 10 | 3 | 180 | visual demonstration city around Bend Canal |
| `hard_volga_heights_evening` | evening | 45 | 14 | 5 | 200 | large terraced city, peak congestion, major spine closure |

The medium demonstration case is intentionally readable on a map: a university
ridge, north slope, canal centre, south bank, and garden suburbs are connected
by curved rows, lanes, diagonal cuts, and a faster central boulevard.  Stations
have meaningful human names in their extra `name` field, such as River Ferry
Terminal, Old Town Exchange, and Hospital Hill Entrance.  The central
bidirectional span `m14_m15` / `m15_m14` of Canal Bend Boulevard is marked as a
major road and closes at minute 4.  In the unclosed fastest plan it is part of
the route from River Ferry Terminal toward East Business Quay, so the closure
exercises committed in-flight traversal and later detours rather than being a
cosmetic event.

`junction.json` remains the small hand-calculated control used by the frozen
worked example.

### Stress and robustness controls

| scenario | robustness condition | expected integrated outcome |
|---|---|---|
| `stress_disconnected_morning` | disconnected component contains the deficit station | legal trace, incomplete redistribution |
| `stress_inaccessible_deficit_daytime` | directed network makes the deficit inaccessible | legal trace, incomplete redistribution |
| `stress_simultaneous_closures_evening` | two independent bidirectional closures at the same minute | legal detour/replanning, complete |
| `stress_mid_edge_closure_morning` | closure is reported while a loaded van is in flight | committed traversal finishes, then detours; complete |
| `stress_full_capacity_daytime` | nonzero imbalances are multiples of capacity 10 | full-load pickups occur; complete |
| `stress_large_imbalance_evening` | 55 scooters must move | complete within deadline |
| `stress_severe_congestion_morning` | arterial morning weights are severely multiplied | legal rerouting around congestion; complete |
| `stress_impossible_deadline_daytime` | two-minute deadline cannot accommodate required trips | legal execution continues late; `deadline_ok=false` |
| `stress_repeated_replans_night` | successive central, north, and south closures | repeated incident handling; complete through high detour |
| `stress_zero_night` | already balanced inventory | zero distance, zero makespan, complete |

Stress inputs are deliberately valid v2 scenarios even when their operational
goal is impossible.  They test terminal status and independent validation, not
schema rejection.

## Regenerating scenarios

```bash
python3 -m benchmarks.generate --check
python3 -m benchmarks.generate --out benchmarks/scenarios
```

Generation is deterministic.  `--check` compares the checked-in files with the
generator output and exits nonzero if any generated file is missing or stale.
Do not hand-edit generated scenario JSON files; change `generate.py`, regenerate,
and rerun tests.

## Running benchmarks

Show the command-line contract:

```bash
python3 -m benchmarks.runner --help
```

Run the visual demonstration case with the default hill-climbing algorithm:

```bash
python3 -m benchmarks.runner \
  --scenario medium_canal_bend_daytime \
  --algorithm hill \
  --seed 0 \
  --out artifacts/demo
```

Run the base or stress suites:

```bash
python3 -m benchmarks.runner --suite base --algorithm greedy --seed 0 --out artifacts/base
python3 -m benchmarks.runner --suite stress --algorithm hill --seed 0 --out artifacts/stress
python3 -m benchmarks.runner --suite all --algorithm greedy,hill --seed 0 --out artifacts/all
```

`--scenario` may be repeated or comma-separated and accepts a scenario ID, file
name, or explicit JSON path.  `--algorithm` accepts `greedy`, `hill`, and
`anneal`.  `--seed` may be repeated.  The runner never fabricates outcomes: it
imports `backend.simulation.Simulation` and `benchmarks.validator.validate` from
the integrated worktree, executes the real simulation, validates the real trace,
and fails with an explicit integration error if those peer boundaries are absent
or broken.

### Exported evidence

For each run the output directory contains:

- `runs/<scenario>.<algorithm>.seed<N>.json` — full contract-shaped run result;
- `routes/<scenario>.<algorithm>.seed<N>.routes.json` — executed external v2
  route sheet, with every actual service as a stop and all edges entered since
  the previous service attached to that stop;
- `traces/<scenario>.<algorithm>.seed<N>.trace.json` — raw chronological trace;
- `allocations/*.csv` and `allocations/*.json` — per-station initial, target,
  validated final inventory, pickups, drop-offs, net change, and target gap;
- `times/*.csv` and `times/*.json` — trace-derived traversal times, service
  times, and road-event times;
- `convergence/*.svg` — dependency-free chart of the observed solver history,
  distinguishing accepted and rejected iterations when reported;
- `summary.csv` and `summary.json` — legality, completeness, deadline status,
  remaining deficit, actual distance, actual fleet makespan, wall-clock runtime,
  replanning latency, convergence length, trace size, and stop count;
- `manifest.json` — file inventory.

These are evidence artifacts, not oracle data.  Metrics come from the independent
validator replaying the trace; the runner does not trust simulator-reported
metrics for correctness.

## Standalone package

After the peer-owned validator and schemas are integrated under
`benchmarks/validator.py` and `benchmarks/schemas/`, build a deterministic zip:

```bash
python3 -m benchmarks.runner \
  --zip artifacts/switchyard_benchmarks.zip \
  --package-only
```

The zip uses the top-level folder `switchyard_benchmarks/` and contains the
original scenarios, generator, README, validator, JSON schemas, and a manifest
with SHA-256 digests.  The command deliberately fails if validator or schema
files are absent, because a partial package would not be standalone.

## Verification

Run the owned regression tests with:

```bash
python3 -m unittest tests.test_benchmarks -v
```

The structural tests always run.  The full integrated stress matrix activates
automatically when `backend.simulation` and `benchmarks.validator` are importable.
In an isolated benchmark worktree those peer modules may be absent; that is an
integration limitation, and final cross-workstream execution should be performed
or curated by the integration lead.  No result should be reported as real unless
it came from that integrated execution path.

## Running the standalone package

Extract the ZIP and open its switchyard_benchmarks directory. Implement a planner in any language using schemas/input.schema.json and schemas/output.schema.json. Record a trace in chronological order. Run the independent Python 3 validator with the following command using your trace filename.

    python3 validator.py scenarios/junction.json my-trace.json

Exit zero indicates a legal trace. Read complete, remaining and deadline_ok separately. A legal empty trace for isolated zones can still leave unmet demand. The full application provides the benchmark runner and visual comparison. The three city scenarios also include conserved target profiles for every selectable period.
