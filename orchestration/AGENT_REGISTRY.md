# Agent registry

Orca run `run_2e0baa8c8cc9`. Astra agents use native Codex dispatch. SWE agents run headless Devin with explicit model arguments in Orca-managed terminals and isolated worktrees. Runtime identity for each SWE was verified in the Devin session store. A task row without a native dispatch may appear ready in Orca while its exact-model terminal is running. Local commits, terminal exits and integrated checks determine acceptance.

| Task | Verified model | Agent session | Orca task | Dispatch / terminal | Worktree | Accepted evidence |
|---|---|---|---|---|---|---|
| [science](briefs/science.md) | gpt-6.2-astra max | ctx_9ea079f5f371 | task_31e2b49b35ca | term_2bef61ee-69c4-4f32-bdaa-7ea6c46007e4 | sw-science | accepted d41c6bd → 33f1565 |
| [frontend](briefs/frontend.md) | gpt-6-astra max | ctx_3126ecbb4128 | task_9ace24ef8432 | term_6ae5c12d-e771-41ec-9765-50645d3b45eb | sw-frontend | accepted 5f4c547 and 254408d; 21 unit tests, 11 browser journeys |
| [graph](briefs/graph.md) | swe-2-1-max | pewter-wish | task_72ad2e02b357 | term_59fe6e28-995d-45cd-91a6-6f6310877b19 | sw-graph | accepted 0b6f435 → c17f950, informed search 870feb4 |
| [solver](briefs/solver.md) | swe-2-1-max | puzzled-deer | task_b71563e047d1 | term_194c01ef-e45e-45ea-a35a-ef7d05f08dd6 | sw-solver | accepted fc80e72 → 0866249; 3,000 paired runs |
| [simulation](briefs/simulation.md) | swe-2-1-max | deciduous-tsunami | task_cd768d8f346c | term_2eb9f728-8fd4-4f60-90ea-b8549b3d6fb4 | sw-simulation | accepted e59cfc9 → 022c0fa, live odometer a153d82 |
| [validation](briefs/validation.md) | swe-2-1-max | infrequent-ditto | task_3a589f42bfce | term_a690c1b7-3379-41d6-b3c0-22f671d9ec87 | sw-validation | accepted d371e06 → d2254e0 |
| [benchmark](briefs/benchmark.md) | swe-2-1-max | metal-camel | task_b515e94e572c | term_32b41774-3f92-4131-a5e1-709a0db64daa | sw-benchmark | accepted 6dad1c2 → fb76edb; 27 city and 10 stress runs |
| [service](briefs/service.md) | swe-2-1-max | valley-shampoo | task_afe2cc5538b6 | term_eb98f880-165f-4583-bca8-ccec917a0dce | sw-service | accepted 3aa6333 → e1d34ff, a171f88 → 25e1e18; live loopback HTTP and browser QA |
| [release](briefs/release.md) | swe-2-1-max | accidental-coral | task_72fa81763a5b | term_b56d00fc-31eb-4153-b654-a1881aacba7c | sw-release | accepted 52ccd87 → eb73e1a; shared-suite CLI and release tests |

| Follow-up | Model | Orca dispatch | Acceptance |
|---|---|---|---|
| Live telemetry and route sheet | gpt-6-astra max | ctx_2fa25cc7b432 | 254408d → e696a1e, real service browser acceptance |
| Adversarial review | gpt-6.2-astra max | ctx_e59a6e526f93 | 21f7c11 → 53ade13 + 4cc3fcc; 13 regressions and 800 independent path comparisons |

All 11 Orca tasks reached completed. Each of the seven Devin processes recorded exit code 0. Review used integrated acceptance evidence, including worktrees whose standalone peers were unavailable.
