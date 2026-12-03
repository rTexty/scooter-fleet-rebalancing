import { escapeHTML as esc, number, signed, colorFor, icon, ALGORITHMS, PERIODS, remainingRows, executionRows, operationSummary, inventoryStates, benchmarkRows, COLORS, stationName } from '../format.js';

const $ = selector => document.querySelector(selector);
const detail = (label, value, unit = '') => `<div><dt>${label}</dt><dd>${value}${unit ? ` <small>${unit}</small>` : ''}</dd></div>`;
const empty = text => `<p class="empty-copy">${text}</p>`;
const statusClass = status => status === 'Complete' ? 'good' : ['Invalid', 'Incomplete'].includes(status) ? 'bad' : 'warning';

export function metrics(snapshot) {
  const m = snapshot.metrics, inspector = snapshot.inspector ?? {};
  const items = [
    ['Stations balanced', `${number(m.balanced)} <small>/ ${snapshot.scenario.stations.length}</small>`, 'Actual inventory'],
    ['Scooters remaining', number(m.remaining), 'Unmet demand'],
    [Number.isFinite(m.traveled_km) ? 'Actual distance' : 'Committed distance', `${number(Number.isFinite(m.traveled_km) ? m.traveled_km : m.distance_km, 2)} <small>km</small>`, `Projected: ${number(m.planned_distance_km, 2)} km`],
    ['Fleet utilization', `${number(Number.isFinite(m.utilization) ? m.utilization * 100 : undefined, 0)} <small>%</small>`, 'Current load / capacity'],
    ['Solver time', `${number(inspector.latency_ms, 1)} <small>ms</small>`, ALGORITHMS[snapshot.algorithm] ?? snapshot.algorithm],
  ];
  $('#metrics').innerHTML = items.map(([label, value, note]) => `<div><dt>${label}</dt><dd>${value}</dd><span>${esc(note)}</span></div>`).join('');
  const summary = operationSummary(snapshot);
  const traffic = summary.trafficMin === summary.trafficMax ? `${number(summary.trafficMin, 2)}×` : `${number(summary.trafficMin, 2)}–${number(summary.trafficMax, 2)}×`;
  const facts = [
    ['Committed makespan', `${number(m.makespan_minutes, 1)} min`, 'Service-reported actual makespan includes occupied roads through their committed exit time.'],
    ['Est. remaining', snapshot.status === 'incomplete' ? 'Unresolved' : `${number(summary.remainingMinutes, 1)} min`, 'Projected finish minus the simulation clock; unavailable for incomplete runs.'],
    ['Fleet onboard', `${number(summary.onboard)} scooters`, 'Actual scooters carried by the entire fleet.'],
    ['Active vans', `${number(summary.active)} / ${snapshot.vehicles.length}`, 'Vans currently traversing a road. Ready vans remain visible in Dispatch.'],
    ['Current traffic', traffic, `${summary.trafficChanged} directed roads have a changed multiplier. Applies to future entries.`],
    ['Last event latency', snapshot.incidents?.length ? `${number(summary.eventLatency, 2)} ms` : 'No events', 'Repair time returned for the latest road event.'],
  ];
  $('#operation-facts').innerHTML = facts.map(([label, value, help]) => `<div title="${esc(help)}"><dt>${label}</dt><dd>${esc(value)}</dd></div>`).join('');
  $('#operation-facts').hidden = false;
  $('#clock').innerHTML = `${number(snapshot.minute, 1)} <small>min</small>`;
  $('#deadline').textContent = `Deadline ${number(snapshot.scenario.deadline_minutes)} min${m.deadline_ok === false ? ' · exceeded' : ''}`;
  $('#scenario-caption').textContent = `${snapshot.scenario.id} · ${PERIODS[snapshot.scenario.period] ?? snapshot.scenario.period}${snapshot.scenario.synthetic ? ' · synthetic scenario' : ''}`;
}

export function roster(snapshot, selection, kind, query) {
  const matches = text => text.toLowerCase().includes(query.toLowerCase());
  const inventory = kind === 'stations' ? inventoryStates(snapshot) : null;
  $('#roster-count').textContent = kind === 'fleet' ? `${snapshot.vehicles.length} vehicles` : `${snapshot.scenario.stations.length} stations`;
  const rows = kind === 'fleet' ? snapshot.vehicles.filter(vehicle => matches(vehicle.id)).map(vehicle => {
    const index = snapshot.scenario.trucks.findIndex(truck => truck.id === vehicle.id), truck = snapshot.scenario.trucks[index];
    const route = snapshot.routes.find(item => item.truck_id === vehicle.id), color = colorFor(snapshot, vehicle.id);
    const stops = route?.stops.length ?? 0;
    return `<button class="roster-item ${selection?.type === 'vehicle' && selection.id === vehicle.id ? 'selected' : ''}" data-kind="vehicle" data-id="${esc(vehicle.id)}" aria-label="Inspect vehicle ${esc(vehicle.id)}" aria-pressed="${selection?.type === 'vehicle' && selection.id === vehicle.id}"><span class="vehicle-key" style="background:${color}">${index + 1}</span><span class="roster-item-content"><span class="roster-item-title"><strong>${esc(vehicle.id)}</strong><span class="roster-item-status">${vehicle.edge_id ? 'In transit' : stops ? 'Ready' : 'Stopped'}</span></span><span class="roster-item-sub">${number(vehicle.load)} / ${number(truck?.capacity)} scooters · ${stops} stops</span><span class="load-track" aria-hidden="true"><span style="width:${Math.min(100, Math.max(0, vehicle.load / (truck?.capacity || 1) * 100))}%;background:${color}"></span></span></span></button>`;
  }) : [...snapshot.scenario.stations].sort((a, b) => Math.abs(snapshot.inventory[b.id] - b.target) - Math.abs(snapshot.inventory[a.id] - a.target)).filter(station => matches(`${station.name ?? ""} ${station.id} ${station.kind} ${station.node_id}`)).map(station => {
    const { delta, kind, label } = inventory.get(station.id);
    const symbol = kind === 'inaccessible' ? '×' : kind === 'unresolved' ? '!' : delta > 0 ? '+' : delta < 0 ? '−' : '';
    return `<button class="roster-item ${selection?.type === 'station' && selection.id === station.id ? 'selected' : ''}" data-kind="station" data-id="${esc(station.id)}" aria-label="Inspect station ${esc(stationName(snapshot, station.id))}" aria-pressed="${selection?.type === 'station' && selection.id === station.id}"><span class="legend-symbol ${kind}">${symbol}</span><span class="roster-item-content"><span class="roster-item-title"><strong>${esc(stationName(snapshot, station.id))}</strong><span>${signed(delta)}</span></span><span class="roster-item-sub">${label} · ${number(snapshot.inventory[station.id])} stock / ${number(station.target)} target</span></span></button>`;
  });
  $('#roster-list').innerHTML = rows.join('') || empty(query ? 'No matching vehicles or stations.' : 'This scenario has no entries in this list.');
  const incidents = snapshot.incidents ?? [];
  $('#event-count').textContent = incidents.length;
  $('#event-log').innerHTML = incidents.slice(-5).reverse().map(incident => `<div class="event-item"><time>${number(incident.minute, 1)}m</time><div>${esc({ close: 'Road closed', open: 'Road reopened', traffic: 'Traffic changed' }[incident.kind] ?? incident.kind)}<p>${incident.edge_ids.length} directed roads · ${number(incident.latency_ms, 1)} ms repair</p></div></div>`).join('') || empty('No road changes yet. Select a road on the map to test a disruption.');
}

export function inspector(snapshot, selection, tab, bothDirections, expanded) {
  if (tab === 'solver') { $('#inspector-content').innerHTML = solver(snapshot, expanded); return; }
  let html;
  if (selection?.type === 'vehicle') html = vehicleInspector(snapshot, selection.id);
  else if (selection?.type === 'station') html = stationInspector(snapshot, selection.id);
  else if (selection?.type === 'road') html = roadInspector(snapshot, selection.id, bothDirections);
  else html = overview(snapshot);
  $('#inspector-content').innerHTML = html || overview(snapshot);
}

function incidentComparison(snapshot, edgeId) {
  const incident = [...(snapshot.incidents ?? [])].reverse().find(item => item.edge_ids.includes(edgeId));
  if (!incident) return '';
  const before = incident.old_routes, after = incident.new_routes;
  const changed = Array.isArray(before) && Array.isArray(after) ? new Set([...before, ...after].filter(route => JSON.stringify(before.find(old => old.truck_id === route.truck_id)?.stops) !== JSON.stringify(after.find(next => next.truck_id === route.truck_id)?.stops)).map(route => route.truck_id)) : null;
  const routes = value => {
    if (!Array.isArray(value)) return '<p>Route detail was not returned by the service.</p>';
    if (changed?.size === 0) return '<p>Remaining paths unchanged.</p>';
    const active = value.filter(route => route.stops?.length && (!changed || changed.has(route.truck_id)));
    return active.map(route => `<p><strong>${esc(route.truck_id)}</strong> · ${route.stops.map(stop => `${esc(stationName(snapshot, stop.station_id))} [${(stop.edge_ids ?? []).map(esc).join(' → ') || 'at junction'}]`).join('; ')}</p>`).join('') || '<p>No remaining route.</p>';
  };
  return `<section class="repair-comparison"><h3>Latest route repair</h3><dl class="detail-grid">${detail('Projected distance change', signed(incident.delta_km, 2), 'km')}${detail('Finish-time change', signed(incident.delta_minutes, 2), 'min')}</dl><p>${number(incident.latency_ms, 2)} ms · ${esc(incident.mode ?? 'repair')} at ${number(incident.minute, 1)} min</p><details><summary>Before / after routes</summary><div class="route-change"><h4>Before</h4>${routes(incident.old_routes)}<h4>After</h4>${routes(incident.new_routes)}</div></details></section>`;
}

function vehicleInspector(snapshot, id) {
  const vehicle = snapshot.vehicles.find(item => item.id === id), truck = snapshot.scenario.trucks.find(item => item.id === id);
  if (!vehicle || !truck) return '';
  const stops = snapshot.routes.find(route => route.truck_id === id)?.stops ?? [], next = stops[0];
  const edge = snapshot.scenario.edges.find(item => item.id === vehicle.edge_id);
  const enteredClosure = edge && snapshot.closed.includes(edge.id);
  return `<div class="inspector-body"><div class="inspector-title"><span class="vehicle-key" style="background:${colorFor(snapshot, id)}">${snapshot.scenario.trucks.indexOf(truck) + 1}</span><div><h2>${esc(id)}</h2><p>${vehicle.edge_id ? 'On the road' : stops.length ? 'Ready to dispatch' : 'At a junction'} · ${number(truck.capacity)}-scooter capacity</p></div></div><dl class="detail-grid">${detail('Onboard now', `${number(vehicle.load)} <small>/ ${number(truck.capacity)}</small>`, 'scooters')}${detail('Remaining stops', number(stops.length))}${detail('Arrival at', number(vehicle.destination_eta, 1), 'min from start')}${detail('Current junction', esc(vehicle.node))}</dl>${enteredClosure ? '<p class="alert-note">This vehicle already entered the closed road. It finishes at the next junction at its original entry cost.</p>' : ''}<section class="detail-section"><h3>${edge ? 'Committed road' : 'Current position'}</h3><p>${edge ? `${esc(edge.from)} → ${esc(edge.to)} · ${number(vehicle.progress * 100)}% traversed${Number.isFinite(vehicle.eta) ? ` · Next junction at ${number(vehicle.eta, 1)} min` : ''}` : `Stopped at ${esc(vehicle.node)}.`}</p>${edge ? `<button class="text-button" data-kind="road" data-id="${esc(edge.id)}">Inspect this road ${icon('arrow')}</button>` : ''}</section><section class="detail-section"><h3>Next planned service</h3>${Number.isFinite(vehicle.destination_eta) ? `<p>In ${number(Math.max(0, vehicle.destination_eta - snapshot.minute), 1)} min · destination ${esc(stationName(snapshot, vehicle.destination ?? next?.station_id))}</p>` : ''}${next ? `<div class="next-stop"><strong>${esc(stationName(snapshot, next.station_id))}</strong><button class="text-button" data-kind="station" data-id="${esc(next.station_id)}">Inspect ${icon('arrow')}</button></div><p>${next.pickup ? `Pick up ${number(next.pickup)} scooters` : `Drop off ${number(next.drop)} scooters`} · ${next.edge_ids.length} remaining road segments</p>` : '<p>No remaining stops are assigned.</p>'}</section><section class="detail-section"><p>Route changes begin at the next free junction. Stock and onboard load change only at executed service stops.</p></section></div>`;
}

function stationInspector(snapshot, id) {
  const station = snapshot.scenario.stations.find(item => item.id === id);
  if (!station) return '';
  const actual = snapshot.inventory[id], { delta, kind, label } = inventoryStates(snapshot).get(id);
  const accessNote = kind === 'inaccessible' ? 'No open directed path reaches this station from any fleet anchor. Entered roads finish at their next junction before this access check.' : kind === 'unresolved' ? 'Residual inventory remains in an incomplete run. A road path exists, but a feasible completion has not been returned.' : '';
  const planned = snapshot.routes.flatMap(route => route.stops.filter(stop => stop.station_id === id).map(stop => ({ ...stop, truck_id: route.truck_id })));
  return `<div class="inspector-body"><div class="inspector-title"><div><h2>${esc(stationName(snapshot, id))}</h2><p>${esc(id)} · ${esc(station.kind ?? 'Station')} · junction ${esc(station.node_id)}</p></div></div><div class="inventory-comparison"><div><span>Actual stock</span><strong>${number(actual)}</strong></div><div><span>Target stock</span><strong>${number(station.target)}</strong></div></div><p class="inventory-message"><span class="tag ${kind === 'balanced' ? 'good' : ['inaccessible', 'unresolved'].includes(kind) ? 'bad' : 'warning'}">${label}</span> ${delta === 0 ? 'Balanced. Actual stock matches the target.' : delta > 0 ? `${number(delta)} surplus scooters available for pickup.` : `${number(-delta)} scooters needed to reach the target.`}</p>${accessNote ? `<p class="alert-note">${accessNote}</p>` : ''}<section class="detail-section"><h3>Planned visits</h3>${planned.map(stop => `<div class="next-stop"><button class="text-button" data-kind="vehicle" data-id="${esc(stop.truck_id)}">${esc(stop.truck_id)} ${icon('arrow')}</button><span>${stop.pickup ? `Pick up ${number(stop.pickup)}` : `Drop off ${number(stop.drop)}`}</span></div>`).join('') || '<p>No visit is currently assigned.</p>'}</section><section class="detail-section"><h3>Inventory accounting</h3><p>Initial stock ${number(station.available)}. Current stock ${number(actual)}. Planned pickups and deliveries have not been applied to the live count.</p></section></div>`;
}

function roadInspector(snapshot, id, bothDirections) {
  const road = snapshot.scenario.edges.find(edge => edge.id === id);
  if (!road) return '';
  const closed = snapshot.closed.includes(id), factor = snapshot.traffic?.[id] ?? 1;
  const occupants = snapshot.vehicles.filter(vehicle => vehicle.edge_id === id);
  return `<div class="inspector-body"><div class="inspector-title"><div><h2>${esc(road.from)} → ${esc(road.to)}</h2><p>${esc(id)}</p></div></div><dl class="detail-grid">${detail('Road state', `<span class="tag ${closed ? 'bad' : 'good'}">${closed ? 'Closed' : 'Open'}</span>`)}${detail('Length', number(road.distance_km, 2), 'km')}${detail('Next entry cost', number(road.travel_minutes?.[snapshot.scenario.period] * factor, 2), 'min')}${detail('Traffic factor', `${number(factor, 2)}×`)}</dl>${incidentComparison(snapshot, id)}<form id="road-form" class="road-form"><label class="field">Directed road<select id="road-select">${snapshot.scenario.edges.map(edge => `<option value="${esc(edge.id)}" ${edge.id === id ? 'selected' : ''}>${esc(edge.from)} → ${esc(edge.to)}</option>`).join('')}</select></label><label class="check-label"><input id="both-directions" type="checkbox" ${bothDirections ? 'checked' : ''}>Apply to both directions when present</label><div class="road-actions"><button class="button danger" type="button" data-event="close" data-write>Close road</button><button class="button" type="button" data-event="open" data-write>Reopen</button></div><label class="field">Travel-time multiplier<input id="road-factor" type="number" min="0.01" step="0.01" value="${factor}" required></label><button class="button" type="submit" data-write>Apply traffic</button><p class="field-hint">1× is the original travel time. Changes affect future road entries.</p></form><section class="detail-section"><h3>Vehicles already on this road</h3><p>${occupants.length ? occupants.map(vehicle => `${esc(vehicle.id)} (${number(vehicle.load)} scooters)`).join(', ') : 'None.'}</p><p>Entered edges finish at their original cost. Rerouting starts at the next junction; onboard inventory is preserved.</p></section></div>`;
}

function overview(snapshot) {
  const states = inventoryStates(snapshot);
  const imbalanced = snapshot.scenario.stations.map(station => ({ station, ...states.get(station.id) })).filter(item => item.delta !== 0).sort((a, b) => Math.abs(b.delta) - Math.abs(a.delta));
  const largest = Math.max(1, ...imbalanced.map(item => Math.abs(item.delta)));
  const ranking = imbalanced.slice(0, 8).map(({ station, delta, label }) => `<button class="imbalance-row ${delta < 0 ? 'deficit' : 'surplus'}" data-kind="station" data-id="${esc(station.id)}" aria-label="Inspect ${esc(stationName(snapshot, station.id))}, ${esc(label)}, imbalance ${signed(delta)}"><span class="imbalance-value">${signed(delta)}</span><span class="imbalance-bar"><i aria-hidden="true" style="width:${100 * Math.abs(delta) / largest}%"></i><span>${esc(stationName(snapshot, station.id))}</span></span></button>`).join('');
  const next = (snapshot.scenario.events ?? []).find(event => event.at_minute > snapshot.minute);
  return `<div class="inspector-body"><div class="inspector-title"><div><h2>Network overview</h2><p>${imbalanced.length} stations out of balance · ${number(snapshot.metrics.remaining)} scooters still needed</p></div></div><dl class="detail-grid">${detail('Vehicles', number(snapshot.vehicles.length))}${detail('Stations', number(snapshot.scenario.stations.length))}${detail('Closed roads', number(snapshot.closed.length))}${detail('Projected finish', snapshot.status === 'incomplete' ? 'Unresolved' : number(snapshot.metrics.planned_makespan_minutes, 1), snapshot.status === 'incomplete' ? '' : 'min')}</dl><section class="detail-section"><h3>Largest inventory gaps</h3><div class="imbalance-ranking">${ranking || '<p>All station targets are met.</p>'}</div><p style="margin-top:12px">Actual stock minus target. Select a station to inspect its planned visits.</p></section><section class="detail-section"><h3>Next scheduled event</h3><p>${next ? `Closure at ${number(next.at_minute, 1)} min on ${next.edge_ids.map(esc).join(', ')}.` : 'No future scheduled events in this scenario.'}</p></section></div>`;
}

function solver(snapshot, expanded) {
  const info = snapshot.inspector ?? {}, history = info.history ?? [];
  const finite = history.filter(point => Number.isFinite(point.distance_km) && Number.isFinite(point.iteration));
  let chart = empty('No convergence history returned for this plan.');
  if (finite.length) {
    const low = Math.min(...finite.map(point => point.distance_km)), high = Math.max(...finite.map(point => point.distance_km));
    const first = finite[0].iteration, last = finite.at(-1).iteration;
    const points = finite.map(point => `${26 + 204 * (point.iteration - first) / (last - first || 1)},${94 - 66 * (point.distance_km - low) / (high - low || 1)}`).join(' ');
    chart = `<svg class="solver-chart" viewBox="0 0 250 128" role="img" aria-label="Distance by solver iteration, from ${number(high, 2)} to ${number(low, 2)} kilometers"><path d="M26 20V94H232" fill="none" stroke="#dce0e8"/><polyline points="${points}" fill="none" stroke="#5055d8" stroke-width="2"/><text x="26" y="13">${number(high, 2)} km</text><text x="26" y="114">${number(first)}</text><text x="220" y="114" text-anchor="end">${number(last)} iter.</text></svg><div class="solver-values"><span>Minimum projected distance<strong>${number(low, 2)} km</strong></span><span>Iterations returned<strong>${history.length}</strong></span></div>`;
  }
  return `<div class="inspector-body"><div class="inspector-title"><div><h2>${esc(ALGORITHMS[snapshot.algorithm] ?? snapshot.algorithm)}</h2><p>Latest planning pass</p></div></div><dl class="detail-grid">${detail('Planning time', number(info.latency_ms, 2), 'ms')}${detail('Unassigned', number(info.unassigned))}${detail('Expanded nodes', number(info.expanded?.length))}${detail('Accepted moves', number(Array.isArray(info.history) ? history.filter(point => point.accepted).length : undefined))}</dl><section class="detail-section"><h3>Convergence · projected distance</h3>${chart}</section><section class="detail-section"><label class="check-label"><input id="show-expanded" type="checkbox" ${expanded ? 'checked' : ''}>Show expanded nodes on the map</label><p class="field-hint">Expansion data belongs to the latest planning pass, not vehicle travel.</p></section>${history.length ? `<details class="detail-section"><summary>Iteration values</summary><div class="table-scroll"><table><thead><tr><th>Iteration</th><th>Projected km</th><th>Projected min</th><th>Accepted</th></tr></thead><tbody>${history.slice(-12).map(point => `<tr><td>${number(point.iteration)}</td><td>${number(point.distance_km, 2)}</td><td>${number(point.makespan_minutes, 2)}</td><td>${point.accepted ? 'Yes' : 'No'}</td></tr>`).join('')}</tbody></table></div></details>` : ''}</div>`;
}

export function routeSheet(snapshot, truckId, mode) {
  $('#sheet-vehicle').textContent = truckId ?? '';
  $('#export-route').disabled = !truckId;
  $('#sheet-caption').textContent = mode === 'remaining' ? 'Projected service stops, starting with actual onboard load. Road km exclude the committed edge.' : 'Trace timeline · minutes from start. Road km are counted at entry; duration requires an exit. Service is instantaneous.';
  if (!truckId) { $('#route-table').innerHTML = empty('Select a vehicle to see its route sheet.'); return; }
  const rows = mode === 'remaining' ? remainingRows(snapshot, truckId) : executionRows(snapshot, truckId);
  if (!rows.length) { $('#route-table').innerHTML = empty(mode === 'remaining' ? 'No remaining service stops for this vehicle.' : 'This vehicle has no recorded traversal or service.'); return; }
  $('#route-table').innerHTML = mode === 'remaining' ? `<table><thead><tr><th>Stop</th><th>Station</th><th class="table-number">Pickup</th><th class="table-number">Drop-off</th><th class="table-number">Projected load</th><th class="table-number">Projected road km</th><th>Remaining road path</th></tr></thead><tbody>${rows.map(row => `<tr><td>${row.stop}</td><td>${esc(stationName(snapshot, row.station))}</td><td class="table-number pickup">${number(row.pickup)}</td><td class="table-number drop">${number(row.drop)}</td><td class="table-number">${number(row.load)} scooters</td><td class="table-number">${number(row.distance, 2)} km</td><td class="route-path">${row.edge_ids.map(esc).join(' → ') || 'At this junction'}</td></tr>`).join('')}</tbody></table>` : executionTable(snapshot, rows);
}

function executionTable(snapshot, rows) {
  return `<table><thead><tr><th>Action</th><th>Road / station</th><th class="table-number">Entered / at</th><th class="table-number">Exited / at</th><th class="table-number">Actual duration</th><th class="table-number">Actual road km</th><th class="table-number">Pickup</th><th class="table-number">Drop-off</th><th class="table-number">Load after</th></tr></thead><tbody>${rows.map(row => `<tr><td>${row.kind === 'road' ? 'Travel' : 'Service'}<small class="ledger-note ${row.state === 'Completed' ? '' : 'pending'}">${esc(row.state)}</small></td><td>${row.kind === 'road' ? `${esc(row.from)} → ${esc(row.to)}<small class="ledger-note">${esc(row.edge_id)}</small>` : `${esc(stationName(snapshot, row.station))}<small class="ledger-note">${esc(row.service_id)}</small>`}</td><td class="table-number">${number(row.start, 2)} min</td><td class="table-number">${number(row.end, 2)} min</td><td class="table-number">${number(row.duration, 2)} min</td><td class="table-number">${number(row.distance, 2)} km</td><td class="table-number pickup">${number(row.pickup)}</td><td class="table-number drop">${number(row.drop)}</td><td class="table-number">${number(row.load)} scooters</td></tr>`).join('')}</tbody></table>`;
}

export function benchmarks(results) {
  const rows = benchmarkRows(results), groups = new Map();
  for (const row of rows) {
    const key = JSON.stringify([row.scenario, row.seed]);
    groups.set(key, [...(groups.get(key) ?? []), row]);
  }
  $('#benchmark-summary').innerHTML = `<h2>${rows.length} runs. Every outcome visible.</h2><p>Distance by strategy, grouped by the same scenario and seed. Actual entered-road distances in kilometers.</p>`;
  $('#benchmark-chart').innerHTML = [...groups.values()].map(group => {
    const max = Math.max(0, ...group.map(row => Number.isFinite(row.distance) ? row.distance : 0));
    return `<section class="chart-group"><h3>${esc(group[0].scenario)} · seed ${esc(group[0].seed)}</h3>${group.map(row => `<div class="chart-row ${row.status !== 'Complete' ? 'invalid' : ''}"><span>${esc(ALGORITHMS[row.algorithm] ?? row.algorithm)}</span><div class="chart-bar-track"><div class="chart-bar" style="width:${Number.isFinite(row.distance) && max > 0 ? row.distance / max * 100 : 0}%;background:${COLORS[Math.max(0, Object.keys(ALGORITHMS).indexOf(row.algorithm))]}" aria-hidden="true"></div></div><strong>${number(row.distance, 2)} km</strong></div>`).join('')}</section>`;
  }).join('');
  $('#benchmark-table').innerHTML = `<table><thead><tr><th>Scenario / seed</th><th>Strategy</th><th>Outcome</th><th class="table-number">Actual distance</th><th class="table-number">Actual finish</th><th class="table-number">Remaining</th><th class="table-number">Compute</th></tr></thead><tbody>${rows.map(row => `<tr><td>${esc(row.scenario)} / ${esc(row.seed)}</td><td>${esc(ALGORITHMS[row.algorithm] ?? row.algorithm)}</td><td><span class="tag ${statusClass(row.status)}">${row.status}</span>${row.errors.length ? `<details><summary>Validation details</summary>${row.errors.map(error => `<p>${esc(error)}</p>`).join('')}</details>` : ''}</td><td class="table-number">${number(row.distance, 2)} km</td><td class="table-number">${number(row.duration, 2)} min</td><td class="table-number">${number(row.remaining)}</td><td class="table-number">${number(row.runtime, 2)} ms</td></tr>`).join('')}</tbody></table>`;
  $('#benchmark-note').hidden = false;
  $('#export-benchmark').disabled = !results.length;
}
