# Common v2 benchmark integration

## Scope

`scripts/common_benchmark.py` is the release-time adapter between the frozen Switchyard runner contract (`benchmarks.runner.run_case`) and the original team's supplied v2 evaluator. It selects archive or local cases, runs fresh strategy/seed combinations, exports the executed route sheet with explicit `edge_ids`, independently replays that sheet, and writes CSV/JSON evidence. It does not implement a solver, simulator, validator, or evaluator itself; those remain in their owning modules or in the supplied archive.

The adapter uses kilometres for distance and minutes for elapsed time. Vehicle capacity remains ten. It never substitutes zero, a baseline value, or a hand-written outcome for an unmeasured metric: missing values are JSON `null` and empty CSV cells.

## Supplied archive provenance

The operator-supplied archive is `~/Downloads/AyuGram Desktop/benchmarks_v2.zip`. It is third-party material supplied locally for evaluation. No author or license file was identified in the archive listing or README, so the archive, its code, and extracted copies must not be committed or redistributed. The adapter reads it in place only.

| Fingerprint | SHA-256 / value |
|---|---|
| whole zip | `7dd6c9f8ff074483a3a477e8caa593c422783af6204f1bae64c200c528e63d7d` |
| zip size | 4,465,307 bytes |
| `benchmarks_v2/benchmark.py` | `20aafab6e95d3930856facebdc01c571ba0c60bfcc03573743e2cca2ec432e09` |
| `benchmarks_v2/manifest.json` | `2d565e01863157d43734cd97a441672a9371c2cdd3b79d333221d0c687b72db6` |
| manifest total | 1,000 cases |

Independent offline inspection on 2 December 2026 found a clean zip CRC check, no unsafe member names, no license-like entries, no zip comment, and zero case-hash mismatches. Manifest counts are 331 easy, 330 medium, 330 hard and 9 named edge-control cases. The full-suite option therefore means all 1,000 manifest cases, including those 9 controls.

The evaluator capability comes from the original team's `benchmarks_v2/benchmark.py`, not from Switchyard code. As described by its README and implementation, it validates official v2 weighted-graph cases, replays per-van stop sequences in time order, checks explicit paths for connectivity, closure state, deadline, capacity and stock, and reports unmet target, coverage, makespan, distance, vehicle minutes, reroutes, completion, final stock, traversals, visits and unserved stops. Its supplied greedy implementation is only a reference baseline; the adapter never calls it as a Switchyard result.

## Offline trust boundary

The adapter:

1. opens the zip with Python `zipfile` and never extracts it;
2. rejects absolute, parent-traversal, backslash and Windows-drive member names;
3. verifies the zip CRC, the manifest member hash, and every manifest case hash before selection;
4. optionally pins the whole zip with `--expect-sha256`;
5. statically rejects evaluator imports outside the observed offline standard-library allowlist;
6. compiles a fresh in-memory evaluator module for every evaluation, so evaluator caches and mutable module state do not accumulate across rows;
7. deep-copies every case before passing it to the internal runner and deep-copies case/solution inputs before external replay.

This is a trust-reduction measure, not a complete security sandbox. Running third-party Python still requires the operator's trust in the supplied zip. The adapter's licensing boundary is strict: no third-party source is copied into this repository, test suite, generated route files, or documentation.

## CLI use

Probe the archive and benchmark-role availability without running cases:

```bash
python3 scripts/common_benchmark.py --probe \
  --expect-sha256 7dd6c9f8ff074483a3a477e8caa593c422783af6204f1bae64c200c528e63d7d \
  --out artifacts/common-benchmark/probe
```

Run selected cases and strategies:

```bash
python3 scripts/common_benchmark.py \
  --cases edge_closure_detour easy_daytime_s11 \
  --strategies greedy hill anneal \
  --seeds 11 23 47 \
  --budget 60 \
  --expect-sha256 7dd6c9f8ff074483a3a477e8caa593c422783af6204f1bae64c200c528e63d7d \
  --out artifacts/common-benchmark/smoke
```

Run the full 1,000-case tournament after the internal engine is integrated:

```bash
python3 scripts/common_benchmark.py --all \
  --strategies greedy hill anneal \
  --seeds 11 23 47 \
  --budget 60 \
  --expect-sha256 7dd6c9f8ff074483a3a477e8caa593c422783af6204f1bae64c200c528e63d7d \
  --out artifacts/common-benchmark/full-v2
```

`--cases` accepts whitespace- or comma-separated manifest IDs. `--case-json PATH` may be repeated for local JSON cases. The default strategies are `greedy`, `hill` and `anneal`; the default seed is `0`; the default budget is `60`. The command exits non-zero when rows are errors, mismatches, invalid, or incomplete unless `--allow-incomplete` is deliberately used for diagnosis.

## Exact artifact and message/file names

Every run writes these exact filenames in the selected output directory:

| Artifact | Exact name or pattern |
|---|---|
| CSV statistics | `common-benchmark-summary.csv` |
| JSON statistics/provenance | `common-benchmark-summary.json` |
| local operator handoff | `OPERATOR_MESSAGE.txt` |
| exported explicit route input | `routes/<case_id>.<strategy>.seed<seed>.solution.json` |
| successful external replay | `external/<case_id>.<strategy>.seed<seed>.external.json` |
| external evaluator error detail | `external/<case_id>.<strategy>.seed<seed>.external-error.json` |

The machine-readable benchmark-role lines are exactly:

```text
BENCHMARK_ROLE_AVAILABLE: benchmarks.runner.run_case import succeeded
BENCHMARK_ROLE_UNAVAILABLE: benchmarks.runner.run_case import failed; the internal engine tournament is deferred to the lead
```

The unavailable line may be followed by the import exception detail. `OPERATOR_MESSAGE.txt` is a local file only. No message is sent by the adapter.

For the human operator, the official brief requires an allocation PDF in Telegram but does not specify an exact Telegram filename in `docs/requirements.md`; it specifies the Moodle pattern `TeamName.PDF`. Do not invent a team filename or submit anything from this adapter. If the lead needs copy-ready benchmark-role text, the following is the exact local handoff message template, still unsent:

```text
COMMON_BENCHMARK_ROLE_CONFIRMATION: Please confirm whether the shared v2 benchmark is accepted for the bonus role. Evidence files: common-benchmark-summary.csv and common-benchmark-summary.json. Explicit route inputs: routes/*.solution.json.
```

## Row statuses and independent comparison

CSV fields are fixed in `scripts/common_benchmark.py` (`CSV_FIELDS`). Important fields are `status`, `mismatch`, `mismatch_fields`, internal validity/completion/deadline/metrics, external completion/deficit/coverage/metrics, runner timing, error text, and the two artifact paths.

Status meanings:

| Status | Meaning |
|---|---|
| `ok` | internal execution and external replay are complete, timely, valid and numerically consistent |
| `mismatch` | both sides produced metrics, but at least one compared field differs |
| `incomplete` | the two sides agree that execution is not complete, or the internal run is late without a metric mismatch |
| `internal_invalid` | internal validation marked the trace invalid and no higher-priority metric mismatch was detected |
| `internal_error` | the runner raised or omitted contract keys before producing a usable route export |
| `route_export_error` | a stop lacks explicit `edge_ids` or has invalid service quantities |
| `external_error` | the original evaluator rejected the case or route sheet |

The adapter compares internal `distance_km`, `makespan_minutes`, `complete`, `remaining` and station `inventory` against external `distance_km`, `makespan_minutes`, `complete`, `unmet_target` and `final_stock`. A mismatch is evidence that the executed trace, route export, or independent replay differ. It is never overwritten with either side's preferred value.

The external evaluator rejects deadline overrun as an error rather than returning a separate `deadline_ok` flag. The adapter therefore preserves the internal deadline flag in its own column and records evaluator rejection as `external_error`. A late internal run is not converted into a successful one.

## Explicit routes and state isolation

Every exported stop must contain `edge_ids`, including an empty list for service at the current node. Omitting the field would invoke the evaluator's automatic pathfinding and would not test the Switchyard router, so the adapter rejects that export before evaluation. Route files contain only the external solution shape: `routes`, `truck_id`, `stops`, `station_id`, `pickup`, `drop`, and `edge_ids`.

Each case/strategy/seed row receives a fresh deep copy of the input case. Each external replay compiles a fresh evaluator module in memory. Output rows are independent records rather than cumulative aggregate state. The adapter cannot prove that a peer runner has no hidden global cache; that remains a peer-contract requirement, but no case mutation or evaluator state is introduced by this adapter.

## Verification evidence and current limit

Regression tests were written before the adapter. The first run failed at import time with `ModuleNotFoundError: No module named 'scripts.common_benchmark'`, establishing the red state. After implementation, additional regressions covered runner import-path setup and Windows-drive archive members.

Current local evidence:

| Check | Result |
|---|---|
| `python3 -m unittest tests.test_common -v` | 17 tests passed |
| original evaluator on the deterministic tiny control | complete, unmet target 0, 4.9 km, 8.0 minute makespan, 11.0 vehicle-minutes |
| adapter CLI with a controlled hand-calculated runner fixture and the real supplied evaluator | exit 0, row `ok`, exported `A_X,X_C,C_D`, external result 4.9 km / 8.0 minutes |
| `python3 scripts/common_benchmark.py --probe` | archive verified; role unavailable because `benchmarks.runner` is not yet integrated |
| `python3 scripts/common_benchmark.py --all --strategies greedy` while the runner is absent | all 1000 manifest cases selected and hash-read; zero fake rows; explicit unavailable exit 2 |
| `sh scripts/test.sh` | 50 tests discovered; 49 passed and 1 import error remains: `ModuleNotFoundError: No module named 'backend.simulation'` from `tests/test_integrated_junction.py` |

The controlled runner fixture is an adapter smoke test only. It is not a Switchyard engine measurement and must not be reported as one. At this commit point the peer-owned `benchmarks.runner`, `backend.simulation`, and `benchmarks.validator` files are absent in this worktree. Consequently no real full tournament or real engine/third-party paired measurement has been produced here. Per the release brief, that integration is deferred to the lead rather than emulated.

## Late integration runbook

When peer-owned modules are present, the lead should:

1. run `sh scripts/test.sh` and require the root discovery suite to pass;
2. run the probe command above and require the exact `BENCHMARK_ROLE_AVAILABLE` line;
3. run the selected-case smoke command, inspect every non-`ok` row, and compare route/export/external artifacts for any mismatch;
4. run the full `--all` command with seeds 11, 23 and 47;
5. report invalid, incomplete, late, evaluator-error and mismatch counts before comparing distance or makespan;
6. compare kilometres and makespan only across cases complete and timely for the same strategy pair, with the denominator stated;
7. keep generated artifacts out of the source commit unless the lead intentionally selects result evidence for release documentation.

A full tournament is a measurement of the integrated engine at that time. Earlier controlled smoke output, provider baseline output, or archived metrics must not be presented as Switchyard results.

## Limits

- The external evaluator enforces the official corpus constraints strictly: 150–200 scooters, 2–5 initially empty capacity-ten vans, positive finite distances/times, weekday period metadata, and deadlines within the slot. Internal stress cases outside that envelope can be internally valid but receive `external_error`; this is reported rather than coerced.
- Explicit illegal edges raise evaluator errors. Unreachable automatic legs are evaluator behavior, but automatic legs are deliberately not used by this adapter.
- The static event list is visible to an offline caller. External explicit-route agreement does not prove that the live UI reacts to an unannounced mid-edge closure; that claim requires the separate simulation replay evidence.
- Runtime milliseconds are measured by the peer runner on one machine and are not comparable across hardware or load without repetition.
- The adapter does not calculate global optimality and does not certify the provider baseline. It detects inconsistency and completion for the executed rows only.
