# Switchyard

<!-- impeccable:product-schema 1 -->

## Platform
web

## Stack

The owner selected deck.gl + MapLibre + OpenFreeMap as the next map foundation, replacing the Google-key starter. `map-demo/` is the default application served by `./start.sh` and needs no build or API key. It runs the actual Python simulator on geographic variants of the existing fleet scenarios, with OpenStreetMap roads. Buildings are fully hidden on the simulator map. Internet is required only for the basemap; fleet demand and travel costs are explicitly modeled. The original taxi example remains a separate sample.

The retained offline command center uses plain HTML, CSS and native ES modules. Vendored MapLibre GL JS supplies its map engine; no build, external fonts, remote map tiles, or network assets are required for that surface. Python's same-origin loopback service supplies all operational data.

## Users and purpose
Switchyard presents the business workflow of a scooter fleet dispatcher: place locations, set available and wanted stock, plan truck routes, and follow redistribution on the map. The owner explicitly removed the course-oriented algorithm selection and comparison workflow. Projector and mobile use remain supported. The underlying fleet is simulated, which the UI states plainly.

## Capabilities and constraints
The live map has three workspace sections: Locations, Trucks and Overview. Plan settings apply an example plan and service window only after an explicit action. The service chooses its default routing method internally; the UI has no algorithm picker, comparison, single-step control or diagnostic snapshot export. Practical route history and CSV downloads remain available from a truck. Roads can close, reopen or change traffic cost. A vehicle already on a closing edge finishes that edge at its entry cost, then replans from its next junction with its real load.

Location edits are a draft, with stock steppers and an actual route preview. Applying locations starts a new run; cancelling preserves the existing state. A fixed footer keeps this action visible on mobile. Overview reports stock still to redistribute, balanced locations, truck work, onboard stock and actual versus planned distance. It does not invent revenue, savings or business metrics absent from the model.

The shared backend's research endpoints and the historical offline frontend remain separate from this live product surface.

No production fixture, invented metric, unlicensed third-party visualizer, external publication or remote telemetry. Licensed open-source rendering is explicitly requested. The service contract is `docs/contracts.md`, published by the coordinator. Fixtures belong only in `frontend/tests/`.

## Brand commitments
Product name: Switchyard. Public fleet tools are research references, not source material to copy.

## Accessibility
Native labeled controls, visible keyboard focus, non-color status labels, reduced-motion support and structural mobile layout are required implementation choices. The owner-selected Rebalance reference drives a dark map workspace with compact panels; projector readability requires strong text contrast.
