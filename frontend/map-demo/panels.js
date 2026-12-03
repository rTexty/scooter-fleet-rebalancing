import { roadIds } from '../geometry.js';
import { escapeHTML as esc, number as n, signed, colorFor, icon, operationSummary, inventoryStates, remainingRows, executionRows, stationName } from '../format.js';

const facts = rows => `<dl class="facts">${rows.map(([key, value]) => `<div><dt>${esc(key)}</dt><dd>${esc(value)}</dd></div>`).join('')}</dl>`;
const button = (action, text) => `<button data-action="${action}">${text}</button>`;
const table = (headers, rows) => `<div class="sheet-scroll"><table><thead><tr>${headers.map(h => `<th>${esc(h)}</th>`).join('')}</tr></thead><tbody>${rows.map(row => `<tr>${row.map(cell => `<td>${esc(cell)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;

export function metrics(snapshot) {
  const title = snapshot.scenario.title.replace(/ · \d+ vans$/, '');
  document.querySelector('#scenario-title').textContent = `${title} · ${snapshot.vehicles.length} trucks`;
  document.querySelector('#minute').textContent = `${n(snapshot.minute, 2)} min`;
  document.querySelector('#distance').textContent = Number.isFinite(snapshot.metrics.traveled_km) ? `${n(snapshot.metrics.traveled_km, 2)} km` : 'Unavailable';
  document.querySelector('#remaining').textContent = `${n(snapshot.metrics.remaining)} scooters`;
}

function fleet(s) {
  return s.vehicles.map((v, i) => `<button class="fleet-row" data-vehicle="${esc(v.id)}" style="--color:${colorFor(s, v.id)}">${icon('truck')}<span>Truck ${i + 1}<small>${v.edge_id ? 'Driving' : 'Stopped'} · ${n(v.load)} onboard</small></span><strong>${v.destination_eta != null ? `${n(Math.max(0, v.destination_eta - s.minute), 1)} min` : 'No stop'}</strong></button>`).join('') + button('fleet-size', 'Change fleet size');
}

function timing(s) {
  const o = operationSummary(s), m = s.metrics;
  return facts([
    ['To redistribute', `${n(m.remaining)} scooters`],
    ['Locations balanced', `${n(m.balanced)} / ${s.scenario.stations.length}`],
    ['Estimated time left', Number.isFinite(o.remainingMinutes) ? `${n(o.remainingMinutes, 1)} min` : 'Unresolved'],
    ['Trucks driving', `${o.active} / ${s.vehicles.length}`], ['Scooters onboard', n(o.onboard)],
    ['Actual distance', `${n(m.traveled_km, 2)} km`], ['Planned total distance', `${n(m.planned_distance_km, 2)} km`],
    ['Time limit', `${n(s.scenario.deadline_minutes)} min · ${m.deadline_ok ? 'Within limit' : 'Exceeded'}`],
  ]) + '<p class="muted">Estimates use the current plan and road conditions. Fleet quantities and travel times are simulated.</p>';
}

function vehicle(s, id) {
  const v = s.vehicles.find(item => item.id === id), truck = s.scenario.trucks.find(item => item.id === id);
  if (!v) return '<p>Vehicle unavailable.</p>';
  const rows = remainingRows(s, id);
  return facts([['Onboard', `${n(v.load)} / ${n(truck.capacity)} scooters`], ['Next arrival in', v.destination_eta == null ? 'No stop planned' : `${n(Math.max(0, v.destination_eta - s.minute), 1)} min`]]) +
    `<h3>Remaining stops</h3>${rows.length ? '<p class="muted">Numbered on the map</p><ol class="stop-list">' + rows.map(r => `<li><span class="stop-index">${r.stop}</span><div><strong>${esc(stationName(s, r.station))}</strong><small>${[r.pickup ? `Pick up ${n(r.pickup)}` : '', r.drop ? `Drop off ${n(r.drop)}` : '', `Load after ${n(r.load)}`].filter(Boolean).join(' · ')}</small></div></li>`).join('') + '</ol>' : '<p class="empty">No remaining stops.</p>'}` +
    `<div class="actions">${button('executed', 'Route history')}${button('export-route', 'Download route')}</div>`;
}

function station(s, id) {
  const st = s.scenario.stations.find(item => item.id === id), state = inventoryStates(s).get(id);
  if (!st) return '<p>Station unavailable.</p>';
  return facts([['Inventory', `${n(s.inventory[id])} scooters`], ['Target', `${n(st.target)} scooters`], ['Difference', signed(state.delta)], ['Status', state.label],
    ...(st.access ? [['Truck stops on', st.access.street], ['Walk to location', `${n(st.access.access_m, 1)} m`]] : [])]) +
    `${button('edit-scooters', 'Edit scooters')}<p class="muted">${st.access ? 'The truck stops at the road. The dotted line shows access to the scooters. ' : ''}Stock updates after pickup or delivery.</p>`;
}

function sectionLabel(edge, index) {
  const [x, y] = edge.geometry[0], [endX, endY] = edge.geometry.at(-1);
  const bearing = Math.atan2((endX - x) * Math.cos(y * Math.PI / 180), endY - y);
  const direction = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'][(Math.round(bearing * 4 / Math.PI) + 8) % 8];
  return `Section ${index + 1} · ${direction} · ${n(edge.distance_km * 1000)} m`;
}

function road(s, selection, bothDirections) {
  const whole = selection.type === 'street';
  const ids = new Set(whole ? selection.edgeIds : roadIds(s.scenario, selection.id, bothDirections));
  const edges = s.scenario.edges.filter(e => ids.has(e.id));
  const edge = whole ? edges[0] : s.scenario.edges.find(e => e.id === selection.id);
  const closed = edges.filter(e => s.closed.includes(e.id)).length;
  const state = !closed ? 'Open' : closed === edges.length ? 'Closed' : 'Partly closed';
  const controls = [
    closed < edges.length ? button('close-road', whole ? 'Close street' : 'Close section') : '',
    closed ? button('open-road', whole ? 'Reopen street' : 'Reopen section') : '',
  ].join('');
  const sections = whole ? `<details class="secondary-section"><summary>Individual sections</summary><label>Inspect a direction<select id="road-select"><option value="">Choose a section</option>${edges.map((e, i) => `<option value="${esc(e.id)}">${sectionLabel(e, i)}</option>`).join('')}</select></label></details>` : '';
  return facts([['Access', state], ...(whole ? [['Directed sections', edges.length]] : [['Section length', `${n(edge.distance_km * 1000)} m`]])]) +
    (whole ? '' : `<label class="checkbox"><input id="both-directions" type="checkbox" ${bothDirections ? 'checked' : ''}>Include reverse direction, where present</label>`) +
    `<div class="actions road-actions">${controls}</div>` +
    `<details class="secondary-section" id="traffic-options"><summary>Traffic delay</summary><form id="traffic-form"><label>Travel-time multiplier<input id="traffic-factor" type="number" min="0.1" max="10" step="0.1" value="${whole ? '' : n(s.traffic[edge.id] ?? 1, 1)}" required></label><button data-write type="submit">Apply traffic</button></form></details>` + sections;
}

function execution(s, id) {
  const rows = executionRows(s, id);
  const services = rows.filter(r => r.kind !== 'road');
  return `${button('export-route', 'Download route CSV')}<h3>Completed stops</h3>` +
    (services.length ? table(['Location', 'At minute', 'Picked up', 'Delivered'], services.map(r => [stationName(s, r.station), n(r.start, 1), n(r.pickup), n(r.drop)])) : '<p class="empty">No pickups or deliveries yet.</p>') +
    '<details class="secondary-section"><summary>Travel record</summary><p class="muted">Actual road times and service. A road still in progress has no exit time.</p>' +
    (rows.length ? table(['Action', 'Street / location', 'Entry min', 'Exit min', 'Actual min', 'Edge km', 'Pick up', 'Drop', 'Load'], rows.map(r => [
      r.kind === 'road' ? r.state : 'Service', r.kind === 'road' ? s.scenario.edges.find(e => e.id === r.edge_id)?.name : stationName(s, r.station),
      n(r.start, 3), n(r.end, 3), n(r.duration, 3), n(r.distance, 3), n(r.pickup), n(r.drop), n(r.load),
    ])) : '<p class="empty">No journeys recorded yet.</p>') + '</details>';
}

export function panel(snapshot, selection, bothDirections = true) {
  if (!snapshot) return;
  const titles = { fleet: 'Trucks', timing: 'Overview', executed: 'Route history' };
  let title = titles[selection?.type];
  if (selection?.type === 'vehicle') title = selection.id.replace('van_', 'Truck ');
  if (selection?.type === 'station') title = stationName(snapshot, selection.id);
  if (selection?.type === 'street') title = selection.name;
  if (selection?.type === 'road') title = snapshot.scenario.edges.find(e => e.id === selection.id)?.name;
  const content = { fleet: () => fleet(snapshot), timing: () => timing(snapshot),
    vehicle: () => vehicle(snapshot, selection.id), station: () => station(snapshot, selection.id), road: () => road(snapshot, selection, bothDirections), street: () => road(snapshot, selection, bothDirections), executed: () => execution(snapshot, selection.id) };
  document.querySelector('#details-title').textContent = title ?? 'Details';
  const body = document.querySelector('#details-content');
  const same = body.dataset.selection === `${selection?.type}/${selection?.id}`;
  const trafficOpen = same && body.querySelector('#traffic-options')?.open;
  body.innerHTML = content[selection?.type]?.() ?? '';
  body.dataset.selection = `${selection?.type}/${selection?.id}`;
  if (trafficOpen && body.querySelector('#traffic-options')) body.querySelector('#traffic-options').open = true;
}
