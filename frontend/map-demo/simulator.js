import { request, validateSnapshot } from '../api.js';
import { escapeHTML as esc, csv, download, executionRows } from '../format.js';
import { roadIds } from '../geometry.js';
import { geographicNetwork } from './geographic.js';
import { FleetMap } from './fleet-map.js';
import { metrics, panel } from './panels.js';
import { PointEditor } from './point-editor.js';

const $ = selector => document.querySelector(selector);
let snapshot, catalog, map, selection = null;
let bothDirections = true;
let busy = false, connected = false, playing = false, mapReady = false, timer;
let editor;
let streets = new Map();
const terminal = () => snapshot && ['complete', 'incomplete', 'late'].includes(snapshot.status);
const announce = message => { $('#announcement').textContent = message; };

function controls() {
  for (const id of ['reset', 'apply-plan', 'scenario', 'period', 'fleet-size']) $(`#${id}`).disabled = busy || !connected || Boolean(editor?.active);
  $('#play').disabled = !connected || !mapReady || Boolean(terminal()) || busy && !playing || Boolean(editor?.active);
  $('#edit-points').disabled = busy || !connected || !mapReady || Boolean(editor?.active);
  for (const id of ['configuration', 'fleet', 'timing', 'roads']) $(`#${id}`).disabled = Boolean(editor?.active);
  $('#play').textContent = playing ? 'Pause' : snapshot?.minute > 0 ? 'Resume' : 'Start routes';
  $('#reconnect').disabled = busy;
  for (const button of document.querySelectorAll('[data-write]')) button.disabled = busy || !connected;
  $('#run-status').textContent = editor?.active ? 'Editing draft' : !connected ? 'Disconnected' : busy && !playing ? 'Computing' : ({ complete: 'Complete', incomplete: 'Unresolved demand', late: 'Late' })[snapshot?.status] ?? (playing ? 'Running' : 'Paused');
  for (const [id, types] of [['fleet', ['fleet', 'vehicle', 'executed']], ['timing', ['timing']]]) {
    $(`#${id}`).setAttribute('aria-pressed', String(!$('#details-panel').hidden && types.includes(selection?.type)));
  }
}

function pause() {
  playing = false;
  clearTimeout(timer);
  map?.finish();
  controls();
}

function fail(error, service = true) {
  if (service) connected = false;
  pause();
  $('#notice-text').textContent = `${error.message}${snapshot && service ? ' Showing the last confirmed state. Reconnect before continuing.' : ''}`;
  $('#notice').hidden = false;
  announce(error.message);
}

function syncConfiguration() {
  if (!snapshot) return;
  $('#scenario').value = snapshot.scenario.id;
  $('#period').value = snapshot.scenario.period;
  $('#fleet-size').value = snapshot.vehicles.length;
}

function render(displayMinute) {
  metrics(snapshot);
  // Keep a road edit intact while confirmed simulation snapshots arrive.
  if (!$('#details-panel').hidden && !(playing && document.activeElement?.closest('#traffic-form'))) panel(snapshot, selection, bothDirections);
  if (mapReady) {
    if (map.snapshot === snapshot) map.focus(selection);
    else map.set(snapshot, selection, displayMinute);
  }
  controls();
}

function accept(value, reset = false, displayMinute) {
  const next = validateSnapshot(value);
  geographicNetwork(next.scenario);
  const changed = reset || snapshot?.scenario.id !== next.scenario.id || snapshot?.scenario.layout_revision !== next.scenario.layout_revision;
  snapshot = next; connected = true;
  if (![...$('#scenario').options].some(o => o.value === next.scenario.id)) {
    $('#scenario').add(new Option(next.scenario.title, next.scenario.id));
  }
  if (changed) {
    selection = null; $('#details-panel').hidden = true;
    streets = new Map();
    for (const edge of next.scenario.edges) {
      const named = edge.name && edge.name !== 'Unnamed street';
      const name = named ? edge.name : `Unnamed road ${edge.osm_way_id ?? edge.id}`;
      if (!streets.has(name)) streets.set(name, { type: 'street', id: name, name, edgeIds: [] });
      streets.get(name).edgeIds.push(edge.id);
    }
    closeRoads();
  }
  if (terminal()) playing = false;
  syncConfiguration(); render(displayMinute);
}

async function mutate(path, body, animate = false, fromPlayback = false) {
  if (busy || !connected) return false;
  busy = true; controls(); $('#notice').hidden = true;
  const before = snapshot;
  try {
    const value = await request(path, body);
    const replay = animate && mapReady && (!fromPlayback || playing) && !matchMedia('(prefers-reduced-motion: reduce)').matches;
    accept(value, path === '/api/reset', replay ? before.minute : undefined);
    if (replay) await map.animate(before.minute, 1000 / Number($('#speed').value));
    return true;
  } catch (error) { fail(error); return false; }
  finally { busy = false; syncConfiguration(); controls(); }
}

async function tick() {
  if (!playing) return;
  const started = performance.now();
  const ok = await mutate('/api/step', { minutes: .25 }, true, true);
  if (ok && playing && !terminal()) timer = setTimeout(tick, Math.max(20, 1000 / Number($('#speed').value) - (performance.now() - started)));
  else pause();
}

function closeRoads() {
  $('#roads-panel').hidden = true;
  $('#roads').setAttribute('aria-expanded', 'false');
}

function listStreets() {
  const query = $('#road-search').value.trim().toLowerCase();
  const matches = [...streets.keys()].filter(name => name.toLowerCase().includes(query)).sort((a, b) => a.localeCompare(b));
  $('#street-count').textContent = matches.length ? `${matches.length} of ${streets.size} streets · select a street or click a map section` : 'No streets match this name.';
  $('#street-list').innerHTML = matches.map(name => `<button data-street="${esc(name)}">${esc(name)}</button>`).join('');
}

function browseRoads() {
  pause();
  const open = $('#roads-panel').hidden;
  $('#configuration-panel').hidden = true;
  $('#configuration').setAttribute('aria-expanded', 'false');
  $('#details-panel').hidden = true;
  $('#roads-panel').hidden = !open;
  $('#roads').setAttribute('aria-expanded', String(open));
  selection = open ? { type: 'roads' } : null;
  if (open) { $('#road-search').value = ''; listStreets(); $('#road-search').focus(); }
  else $('#roads').focus();
  render();
}

function select(next) {
  if (next.type === 'road' || next.type === 'street') pause();
  closeRoads();
  selection = next;
  $('#configuration-panel').hidden = true;
  $('#configuration').setAttribute('aria-expanded', 'false');
  $('#details-panel').hidden = false;
  expandDetails(true);
  render();
  announce(`Selected ${next.type}.`);
}

function expandDetails(expanded) {
  $('#details-content').hidden = !expanded;
  $('#details-panel').dataset.collapsed = String(!expanded);
  $('#collapse-details').setAttribute('aria-expanded', String(expanded));
  $('#collapse-details').textContent = expanded ? 'Minimize' : 'Expand';
}

async function reset(restart = false) {
  pause();
  const body = restart ? { scenario_id: snapshot.scenario.id, period: snapshot.scenario.period, fleet_size: snapshot.vehicles.length } : { scenario_id: $('#scenario').value, period: $('#period').value, fleet_size: Number($('#fleet-size').value) };
  if (await mutate('/api/reset', { ...body, algorithm: catalog.default_algorithm })) {
    $('#configuration-panel').hidden = true;
    $('#configuration').setAttribute('aria-expanded', 'false');
    $('#play').focus();
    announce('Plan ready. Start routes when you are ready.');
  }
}

async function roadEvent(kind) {
  if (!['street', 'road'].includes(selection?.type)) return;
  const body = { kind, edge_ids: selection.type === 'street' ? selection.edgeIds : roadIds(snapshot.scenario, selection.id, bothDirections) };
  if (kind === 'traffic') {
    const input = $('#traffic-factor');
    if (!input.reportValidity()) return;
    body.factor = Number(input.value);
  }
  pause();
  if (await mutate('/api/event', body)) announce(`Road ${kind} applied. Entered roads keep their original travel time.`);
}

function exportRoute() {
  if (!selection?.id) return;
  const rows = executionRows(snapshot, selection.id);
  download(`${selection.id}-actual-route.csv`, csv([
    ['Action', 'State', 'Road', 'Station', 'Entered minute', 'Exited minute', 'Actual duration minutes', 'Edge distance km (committed if in progress)', 'Pickup', 'Drop', 'Actual load'],
    ...rows.map(r => [r.kind, r.state, r.edge_id, r.station, r.start, r.end, r.duration, r.distance, r.pickup, r.drop, r.load]),
  ]), 'text/csv');
}

async function connect() {
  if (busy) return;
  pause(); busy = true; controls();
  try {
    const value = await request('/api/scenarios');
    if (!Array.isArray(value.scenarios) || !value.scenarios.length || value.scenarios.some(s => typeof s.id !== 'string') || typeof value.default_algorithm !== 'string' || !Array.isArray(value.algorithms) || !value.algorithms.includes(value.default_algorithm)) throw new Error('The server returned an invalid plan catalog.');
    catalog = value;
    $('#scenario').innerHTML = value.scenarios.map(s => `<option value="${esc(s.id)}">${esc(s.title)}</option>`).join('');
    accept(await request('/api/state'));
    $('#notice').hidden = true;
  } catch (error) { fail(error); }
  finally { busy = false; controls(); }
}

$('#play').addEventListener('click', () => { if (playing) pause(); else { playing = true; controls(); tick(); } });
editor = new PointEditor({ map: () => map, algorithm: () => catalog.default_algorithm, pause, changed: controls, closePanels: () => {
  closeRoads(); $('#details-panel').hidden = true; $('#configuration-panel').hidden = true;
  $('#configuration').setAttribute('aria-expanded', 'false'); selection = null; map.focus(null);
}, apply: async body => {
  try {
    const value = await request('/api/layout', body);
    accept(value, true);
    catalog = { ...catalog, scenarios: [...catalog.scenarios.filter(s => s.id !== value.scenario.id), { id: value.scenario.id, title: value.scenario.title, period: value.scenario.period, fleet_size: value.vehicles.length }] };
    announce('Locations applied. Start routes to dispatch the trucks.');
  } catch (error) {
    if (!error.status || error.status >= 500) fail(error);
    throw error;
  }
} });
$('#edit-points').addEventListener('click', () => { editor.open(snapshot); controls(); });
$('#reset').addEventListener('click', () => reset(true));
$('#plan-form').addEventListener('submit', event => { event.preventDefault(); reset(); });
$('#scenario').addEventListener('change', () => {
  const preset = catalog.scenarios.find(s => s.id === $('#scenario').value);
  if (preset) { $('#period').value = preset.period; $('#fleet-size').value = preset.fleet_size; }
});
$('#configuration').addEventListener('click', () => { closeRoads(); pause(); const open = $('#configuration-panel').hidden; syncConfiguration(); $('#configuration-panel').hidden = !open; $('#configuration').setAttribute('aria-expanded', String(open)); $('#details-panel').hidden = true; selection = null; if (snapshot) render(); if (open) $('#scenario').focus(); });
$('#close-configuration').addEventListener('click', () => { $('#configuration-panel').hidden = true; $('#configuration').setAttribute('aria-expanded', 'false'); $('#configuration').focus(); });
$('#fleet').addEventListener('click', () => snapshot && select({ type: 'fleet' }));
$('#timing').addEventListener('click', () => snapshot && select({ type: 'timing' }));
$('#close-details').addEventListener('click', () => {
  const trigger = ['road', 'street'].includes(selection?.type) ? '#roads' : selection?.type === 'timing' ? '#timing' : '#fleet';
  $('#details-panel').hidden = true;
  selection = null;
  if (snapshot) render();
  $(trigger).focus();
});
$('#collapse-details').addEventListener('click', () => expandDetails($('#details-content').hidden));
matchMedia('(min-width: 701px)').addEventListener('change', event => { if (event.matches) expandDetails(true); });
$('#roads').addEventListener('click', () => { if (snapshot) browseRoads(); });
$('#close-roads').addEventListener('click', browseRoads);
$('#road-search').addEventListener('input', listStreets);
$('#street-list').addEventListener('click', e => {
  const target = e.target.closest('[data-street]');
  if (!target) return;
  const street = streets.get(target.dataset.street);
  select(street);
  map?.fitStreet(street.edgeIds);
  $('#close-details').focus();
});
$('#details-content').addEventListener('submit', event => { event.preventDefault(); if (event.target.id === 'traffic-form') roadEvent('traffic'); });
$('#details-content').addEventListener('change', event => {
  if (event.target.id === 'both-directions') {
    bothDirections = event.target.checked;
    panel(snapshot, selection, bothDirections);
    $('#both-directions').focus();
  }
  if (event.target.id === 'road-select' && event.target.value) select({ type: 'road', id: event.target.value });
});
$('#details-content').addEventListener('click', event => {
  const vehicle = event.target.closest('[data-vehicle]');
  if (vehicle) { select({ type: 'vehicle', id: vehicle.dataset.vehicle }); return; }
  const action = event.target.closest('[data-action]')?.dataset.action;
  if (action === 'fleet-size') {
    $('#configuration').click();
    $('#fleet-size').focus();
    return;
  }
  if (action === 'edit-scooters') { editor.open(snapshot, selection.id); return; }
  if (action === 'close-road') roadEvent('close');
  if (action === 'open-road') roadEvent('open');
  if (action === 'executed') select({ type: 'executed', id: selection.id });
  if (action === 'export-route') exportRoute();
});
$('#reconnect').addEventListener('click', connect);
$('#reload').addEventListener('click', () => location.reload());
$('#fit').addEventListener('click', () => map?.fit());
$('#tilt').addEventListener('click', event => { if (!map) return; const tilted = map.map.getPitch() > 5; map.map.easeTo({ pitch: tilted ? 0 : 45, duration: event.detail === 0 || matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : 250 }); $('#tilt').setAttribute('aria-pressed', String(!tilted)); $('#tilt').textContent = tilted ? '3D' : '2D'; $('#tilt').setAttribute('aria-label', tilted ? 'Switch to tilted map' : 'Switch to flat map'); });
document.addEventListener('pointerdown', () => { document.documentElement.dataset.input = 'pointer'; }, true);
document.addEventListener('keydown', () => { document.documentElement.dataset.input = 'keyboard'; }, true);
document.addEventListener('visibilitychange', () => { if (document.hidden) pause(); });
document.addEventListener('keydown', event => { if (event.key === 'Escape') { if (editor.active) { if (editor.placing) { editor.setPlacing(false); $('#place-point').focus(); } else if (!editor.saving) editor.close(); controls(); return; } pause(); if (!$('#roads-panel').hidden) { closeRoads(); $('#roads').focus(); } selection = null; $('#details-panel').hidden = true; $('#configuration-panel').hidden = true; $('#configuration').setAttribute('aria-expanded', 'false'); if (snapshot) render(); } });
window.addEventListener('pagehide', event => { pause(); if (!event.persisted) map?.destroy(); });

async function initializeMap() {
  try {
    map = new FleetMap($('#map-host'), select, message => fail(new Error(message), false));
    map.onFailure = () => { mapReady = false; fail(new Error('The fleet renderer stopped. Reload the page.'), false); };
    await map.initialize();
    mapReady = true; $('#map-host').dataset.ready = 'true';
    if (snapshot) render();
  } catch (error) { fail(error, false); }
}
connect();
initializeMap();
