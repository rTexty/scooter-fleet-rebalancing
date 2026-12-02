# Switchyard

<!-- impeccable:product-schema 1 -->

## Platform
web

## Stack
Plain HTML, CSS and native ES modules. No production packages, build, external fonts, map tiles, or network assets. Python's same-origin loopback service supplies all operational data.

## Users and purpose
The assigned brief asks for an offline fleet command center for live demonstration, including projector and mobile use. The precise real-world operator persona is unspecified. The working assumption is a dispatcher inspecting a scooter redistribution simulation and comparing routing methods.

## Capabilities and constraints
Show the supplied network, actual inventory, vehicles, remaining routes, execution trace, solver diagnostics and benchmark results. Roads can close, reopen or change traffic cost. Scenario, time slot and algorithm selection reset a run. A vehicle already on a closing edge finishes that edge at its entry cost, then replans from its next junction with its real load.

No production fixture, invented metric, third-party visualizer, external publication or remote telemetry. The service contract is `docs/contracts.md`, published by the coordinator. Fixtures belong only in `frontend/tests/`.

## Brand commitments
Product name: Switchyard. Public fleet tools are research references, not source material to copy.

## Accessibility
Native labeled controls, visible keyboard focus, non-color status labels, reduced-motion support and structural mobile layout are required implementation choices. Projector readability drives strong contrast and a restrained, light map surface.
