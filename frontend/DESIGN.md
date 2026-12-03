# Switchyard map workspace

## Owner-selected replacement foundation

The owner selected deck.gl + MapLibre + OpenFreeMap. The map uses the ready-made Dark style and a 45-degree camera. The owner explicitly requested no buildings: remove the extruded layer and hide basemap building footprints. The live surface now shows actual Python simulation state on an OSM road graph, with explicitly modeled fleet demand. The original taxi example remains separate at `examples/taxi/index.html`.

Mode: Operate. Preserve the approved map presentation. The owner approved the map-first UI critique on 2026-12-03 and requested Unslop and Emil design engineering for implementation.

- **Product:** a map-led dispatch workspace for planning and following scooter redistribution.
- **Character:** calm, exact, operational.
- **World:** street maps and dispatch instruments; graphite surfaces and readable neutral text.
- **Moments:** actual vehicle movement and inventory changes carry the color.
- **Signature:** selecting a van reveals its numbered next stops on the map.

A compact graphite overview shows the plan and remaining work at the upper left. Its settings button opens the same right-hand panel position as other menus. The lower dock contains Start/Pause, speed, elapsed time, actual kilometers and exactly three sections: Locations, Trucks, Overview. Settings require explicit Apply; browsing options never resets a run. Restart and road conditions use secondary disclosures. Algorithm selection, comparisons, step-by-step controls and diagnostic exports are removed from the live map.

Select map objects to open contextual details without pausing playback or finishing the current animated segment. Truck details prioritize next stops; route history prioritizes completed pickups and deliveries, with detailed road times in a disclosure and a CSV download. Overview uses operational language and only supplied data. No full-width metric strips or decorative status animation.

Native MapLibre navigation stays at the upper right. Scooter symbols show actual stock counts, with state colors, 44px targets and accessible quantity/target labels. Overhead cargo-truck symbols use fleet colors matching their routes; the vehicle body rotates with actual projected road travel while its ID badge stays upright. Future paths are dashed; executed trace paths are solid. Selection highlights that van's route and actual remaining stops while other markers retain readable neutral labels. Vehicles follow actual road shapes and committed enter/exit times. Closures leave occupied-edge travel unchanged. On mobile, the inspector becomes a scrollable, collapsible lower sheet above playback. Legend and controls stay available without taking the upper third of the screen.

Motion: 140ms press feedback and 180ms sheet entry with ease-out; no decorative loops, no keyboard-driven transitions, reduced-motion support. Marker positioning belongs to MapLibre: style only inner symbols, never replace its transform or positioning classes. Selection reuses the current display time and never restarts replay. Road drafts retain input focus/value during live updates.

Design methods: [Unslop by Damir Sokolovsky](https://heydamir.design/unslop), CC BY 4.0, and the installed Emil design-engineering skill. No images or new runtime dependencies were added; the map is the product visual.

Acceptance: actual backend API and independent validator, geographic provenance, keyboard selection, error/reconnect behavior, desktop/mobile screenshots, no Google calls or API key. The only external service is OpenFreeMap. The old offline implementation below is historical; local schematic coordinates are never projected onto the geographic surface.

Point authoring extends this workspace through **Locations**. The editor has a scrolling body and a fixed Apply locations footer, with an explicit new-run explanation. On mobile it becomes a lower sheet; selecting a point keeps it in the unobstructed map region. The map shows authored stock counts, hollow road stops and fine dotted on-site access connections. Building footprints are used by the server but stay hidden on the map. A draft pauses playback and changes no live inventory until applied. Existing edit/cancel states, contrast and 44px targets are reused.

The subsequent owner-requested simplification replaces plain number fields with two native − / + steppers and direct numeric entry, moves access explanations into disclosure, and exposes **Edit scooters** from station details. Counts change immediately without moving the map or losing keyboard focus. A balanced draft displays actual solver routes before application; neutral access-road highlights remain useful before a complete assignment exists. There is no decorative animation on counting or marker updates.

## Previous offline direction

Mode: Operate. The owner rejected the light panels, large road relief and dashboard strips after comparing the result with Rebalance. The reference screenshot is visual evidence; changing the renderer alone did not reproduce its hierarchy.

## Direction contract

**Thesis.** The map owns the viewport. A compact dispatch panel and contextual inspector sit above it without becoming a dashboard around it.

**Visual language.** Near-black map ground, charcoal panels, cool readable text and fine gray streets. Fleet colors identify routes and small numbered vehicles. Blue means surplus, red means shortage; values and labels preserve non-color meaning. Default camera is flat. Bounded graph faces are quiet flat polygons, with no fabricated building heights.

**First viewport.** One 316px dispatch panel at the left contains scenario, time slot, strategy, playback, actual metrics and fleet. Timing and road conditions expand in place. The right panel starts with the network overview and ranked actual inventory gaps; selecting a vehicle, station or road opens its details. Map tools sit at the bottom, without full-width metric bands.

**Interaction.** All fleet paths start equally visible. Station ranking rows select the same objects as map markers. Playback follows actual entered/exited edges. A vehicle already on a closing road finishes at the next junction with its real onboard load. Route sheets and benchmark results retain exports and actual versus projected labels.

**Responsive behavior.** Mobile keeps map and playback visible, with explicit Setup, Fleet, Details, Ledger and Metrics drawers. Controls reflect open state. Viewport resizing refits the network; labels hide when clipped or occluded by panels. Projector mode dismisses the side panels.

**Acceptance.** Compare actual rendered desktop/mobile screenshots to `reference-overview.png`; test ranking selection, drawer state, road editing, trace exports and no external runtime requests. Preserve all operational data contracts.

## Remaining difference from the reference

Rebalance includes a real geographic city basemap. Current Switchyard scenarios supply a small local-coordinate network, without longitude/latitude or surveyed city streets. This redesign does not pretend otherwise. A geographic dataset and offline basemap decision remain separate from the implemented visual correction; no new city, street geometry or production inventory has been invented.
