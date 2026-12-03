import { request, validateSnapshot, validateBenchmark } from '../api.js';
import { NetworkMap } from './map.js';
import { roadIds, incidentRoad } from '../geometry.js';
import { escapeHTML as esc, icon, ALGORITHMS, csv, download, remainingRows, executionRows } from '../format.js';
import * as view from './views.js';

const $ = selector => document.querySelector(selector);
const $$ = selector => [...document.querySelectorAll(selector)];
let snapshot = null, catalog = null, selection = null, sheetVehicle = null;
let playing = false, busy = false, connected = false, timer = null;
let rosterKind = 'fleet', inspectorTab = 'details', sheetMode = 'remaining', bothDirections = true, expanded = false;
let benchmarkResults = null;

for (const element of $$('[data-icon]')) element.innerHTML = icon(element.dataset.icon);
const network = new NetworkMap($('#network'), select);
const terminal = () => snapshot && ['complete', 'incomplete', 'late'].includes(snapshot.status);
const announce = message => { $('#announcement').textContent = message; };

function controls() {
  for (const selector of ['#scenario', '#period', '#algorithm', '#reset', '#step']) $(selector).disabled = busy || !connected || !snapshot;
  $('#step').disabled ||= Boolean(terminal());
  $('#play').disabled = !connected || !snapshot || (busy && !playing) || Boolean(terminal());
  $('#play').innerHTML = `${icon(playing ? 'pause' : 'play')}<span id="play-label">${playing ? 'Pause' : 'Play'}</span>`;
  $('#speed').title = '1× advances one simulation minute per second, plus service compute time.';
  $('#run-benchmark').disabled = busy || !connected || !catalog;
  $('#reconnect').disabled = busy;
  $('#export-state').disabled = !snapshot;
  $('#close-planned').disabled = busy || !connected || !snapshot || !incidentRoad(snapshot);
  $('#close-random').disabled = busy || !connected || !snapshot || snapshot.closed.length >= snapshot.scenario.edges.length;
  for (const button of $$('[data-write]')) button.disabled = busy || !connected;
  $('#connection').className = `connection ${connected ? 'connected' : 'error'}`;
  $('#connection').innerHTML = `<span class="status-dot"></span>${connected ? 'Local · connected' : busy ? 'Connecting' : 'Service unavailable'}`;
  if (snapshot) {
    const status = ({ complete: 'Complete', incomplete: 'Unresolved demand', late: 'Deadline exceeded' })[snapshot.status] ?? (playing ? 'Running' : snapshot.minute > 0 ? 'Paused' : 'Ready to run');
    $('#run-status').textContent = status;
    $('#run-status').parentElement.className = `run-state ${snapshot.status}`;
  }
}

function pause(message) {
  playing = false;
  clearTimeout(timer);
  network.finishAnimation();
  controls();
  if (message) announce(message);
}

function fail(error) {
  connected = false;
  pause();
  $('#notice-text').textContent = `${error.message}${snapshot ? ' Showing the last confirmed state.' : ''}`;
  $('#notice').hidden = false;
  announce(error.message);
}

function clearError() { $('#notice').hidden = true; }

function syncConfiguration() {
  if (!snapshot) return;
  $('#scenario').value = snapshot.scenario.id;
  $('#algorithm').value = snapshot.algorithm;
  $('#period').value = snapshot.scenario.period;
}

function render() {
  if (!snapshot) return;
  view.metrics(snapshot);
  view.roster(snapshot, selection, rosterKind, $('#search').value);
  view.inspector(snapshot, selection, inspectorTab, bothDirections, expanded);
  view.routeSheet(snapshot, sheetVehicle, sheetMode);
  network.render(snapshot, selection, expanded && inspectorTab === 'solver');
  controls();
}

function accept(value, reset = false) {
  const next = validateSnapshot(value);
  const different = !snapshot || snapshot.scenario.id !== next.scenario.id;
  snapshot = next;
  connected = true;
  if (reset || different) {
    selection = null;
    sheetVehicle = next.vehicles[0]?.id ?? null;
    network.fit();
  }
  if (terminal()) playing = false;
  syncConfiguration();
  render();
}

async function mutate(path, body, options = {}) {
  if (busy || !connected) return false;
  busy = true;
  clearError();
  controls();
  const before = snapshot;
  try {
    accept(await request(path, body), options.reset);
    if (options.animate && (!options.playback || playing)) await network.animate(before, snapshot, options.duration ?? 350);
    return true;
  } catch (error) { fail(error); return false; }
  finally { busy = false; syncConfiguration(); controls(); }
}

async function tick() {
  if (!playing) return;
  const speed = Number($('#speed').value);
  const ok = await mutate('/api/step', { minutes: 1 }, { animate: true, playback: true, duration: 1000 / speed });
  if (ok && playing && !terminal()) timer = setTimeout(tick, 30);
  else pause();
}

function select(next) {
  if (!snapshot) return;
  if (next?.type === 'road') pause('Playback paused to edit the road.');
  selection = next;
  document.body.classList.add('inspector-open');
  document.body.classList.remove('fleet-open', 'setup-open', 'facts-open');
  syncDrawers();
  inspectorTab = 'details';
  press('[data-inspector]', 'details', 'inspector');
  if (next?.type === 'vehicle') sheetVehicle = next.id;
  render();
  announce(next ? `Selected ${next.type} ${next.id}.` : 'Network overview selected.');
}

function syncDrawers() {
  for (const [control, panel] of [['setup', 'setup'], ['fleet', 'fleet'], ['inspector', 'inspector'], ['sheet', 'ledger'], ['facts', 'facts']]) {
    $(`#toggle-${control}`).setAttribute('aria-pressed', String(document.body.classList.contains(`${panel}-open`)));
  }
}

function press(selector, value, key) {
  for (const button of $$(selector)) {
    const active = button.dataset[key] === value;
    button.classList.toggle('active', active);
    button.setAttribute('aria-pressed', String(active));
  }
}

async function resetRun(changed) {
  pause();
  const scenarioId = $('#scenario').value;
  if (changed === 'scenario') $('#period').value = catalog.scenarios.find(item => item.id === scenarioId)?.period ?? $('#period').value;
  const ok = await mutate('/api/reset', { scenario_id: scenarioId, algorithm: $('#algorithm').value, period: $('#period').value }, { reset: true });
  if (ok) announce('New run loaded. Simulation is paused.');
}

async function event(kind) {
  if (!snapshot || selection?.type !== 'road') return;
  const body = { kind, edge_ids: roadIds(snapshot.scenario, selection.id, bothDirections) };
  if (kind === 'traffic') {
    const input = $('#road-factor');
    if (!input.reportValidity()) return;
    body.factor = Number(input.value);
    if (!Number.isFinite(body.factor) || body.factor <= 0) return;
  }
  if (!body.edge_ids.length) return;
  pause();
  const ok = await mutate('/api/event', body);
  if (ok) announce(`Road ${kind} applied to ${body.edge_ids.length} directed edges. Inventory is unchanged until service.`);
}

async function bootstrap() {
  if (busy) return;
  pause();
  busy = true;
  controls();
  try {
    const data = await request('/api/scenarios');
    if (!Array.isArray(data.scenarios) || !Array.isArray(data.algorithms) || !data.scenarios.length || !data.algorithms.length || data.scenarios.some(item => typeof item.id !== 'string')) throw new Error('The local service has no valid scenarios or strategies to load.');
    catalog = data;
    $('#scenario').innerHTML = data.scenarios.map(item => `<option value="${esc(item.id)}">${esc(item.title ?? item.id)}</option>`).join('');
    $('#algorithm').innerHTML = data.algorithms.map(value => `<option value="${esc(value)}">${esc(ALGORITHMS[value] ?? value)}</option>`).join('');
    $('#benchmark-scenarios').innerHTML = data.scenarios.map(item => `<label class="check-label"><input type="checkbox" name="scenario" value="${esc(item.id)}" ${item.id === data.default_scenario ? 'checked' : ''}>${esc(item.title ?? item.id)}</label>`).join('');
    $('#benchmark-algorithms').innerHTML = data.algorithms.map(value => `<label class="check-label"><input type="checkbox" name="algorithm" value="${esc(value)}" checked>${esc(ALGORITHMS[value] ?? value)}</label>`).join('');
    let initial;
    try { initial = await request('/api/state'); }
    catch (error) {
      if (error.status !== 404) throw error;
      initial = await request('/api/reset', { scenario_id: data.default_scenario ?? data.scenarios[0].id, algorithm: data.default_algorithm ?? data.algorithms[0] });
    }
    accept(initial, !snapshot);
    clearError();
    announce('Local simulation connected. Ready to run.');
  } catch (error) { fail(error); }
  finally { busy = false; controls(); }
}

$('#play').addEventListener('click', () => {
  if (playing) { pause('Playback paused.'); return; }
  if (busy || !connected || terminal()) return;
  playing = true;
  controls();
  announce('Playback started.');
  tick();
});
$('#step').addEventListener('click', async () => { pause(); await mutate('/api/step', { minutes: 1 }, { animate: true }); });
$('#reset').addEventListener('click', () => resetRun());
for (const id of ['scenario', 'period', 'algorithm']) $(`#${id}`).addEventListener('change', () => resetRun(id));
$('#reconnect').addEventListener('click', bootstrap);
$('#search').addEventListener('input', () => { if (snapshot) view.roster(snapshot, selection, rosterKind, $('#search').value); });
$('#clear-selection').addEventListener('click', () => select(null));
$('#zoom-in').addEventListener('click', () => network.viewport(1.25));
$('#zoom-out').addEventListener('click', () => network.viewport(0.8));
$('#fit-map').addEventListener('click', () => network.fit());
$('#fit-workspace').addEventListener('click', () => network.fit());
for (const id of ['close-planned', 'close-random']) $(`#${id}`).addEventListener('click', async () => {
  if (busy || !connected || !snapshot) return;
  const road = incidentRoad(snapshot, id === 'close-random');
  if (!road) { announce('No eligible open road remains.'); return; }
  bothDirections = true;
  select({ type: 'road', id: road });
  await event('close');
});
$('#projector').addEventListener('click', () => { const active = document.documentElement.classList.toggle('focus-map'); $('#projector').setAttribute('aria-pressed', String(active)); network.fit(); });
for (const [id, name] of [['setup', 'setup'], ['fleet', 'fleet'], ['inspector', 'inspector'], ['sheet', 'ledger'], ['facts', 'facts']]) {
  $(`#toggle-${id}`).addEventListener('click', () => {
    const open = !document.body.classList.contains(`${name}-open`);
    if (innerWidth < 760) document.body.classList.remove('setup-open', 'fleet-open', 'inspector-open', 'ledger-open', 'facts-open');
    document.body.classList.toggle(`${name}-open`, open);
    if (name === 'facts') $('#timing-details').open = open;
    syncDrawers();
  });
}
if (innerWidth < 760) document.body.classList.remove('inspector-open');
syncDrawers();
document.addEventListener('visibilitychange', () => { if (document.hidden && playing) pause(); });

document.addEventListener('click', eventObject => {
  const button = eventObject.target.closest('button');
  if (!button) return;
  if (button.dataset.kind) select({ type: button.dataset.kind, id: button.dataset.id });
  if (button.dataset.roster) { rosterKind = button.dataset.roster; press('[data-roster]', rosterKind, 'roster'); if (snapshot) view.roster(snapshot, selection, rosterKind, $('#search').value); }
  if (button.dataset.inspector) { inspectorTab = button.dataset.inspector; press('[data-inspector]', inspectorTab, 'inspector'); render(); }
  if (button.dataset.sheet) { sheetMode = button.dataset.sheet; press('[data-sheet]', sheetMode, 'sheet'); if (snapshot) view.routeSheet(snapshot, sheetVehicle, sheetMode); }
  if (button.dataset.event) event(button.dataset.event);
  if (button.dataset.view) {
    const value = button.dataset.view;
    if (value === 'benchmarks') pause();
    press('[data-view]', value, 'view');
    $('#operations-view').hidden = value !== 'operations';
    $('#benchmarks-view').hidden = value !== 'benchmarks';
  }
});

$('#inspector-content').addEventListener('change', change => {
  if (change.target.id === 'both-directions') bothDirections = change.target.checked;
  if (change.target.id === 'road-select') select({ type: 'road', id: change.target.value });
  if (change.target.id === 'show-expanded') { expanded = change.target.checked; if (snapshot) network.render(snapshot, selection, expanded); }
});
$('#inspector-content').addEventListener('submit', submit => { submit.preventDefault(); if (submit.target.id === 'road-form') event('traffic'); });

$('#benchmark-form').addEventListener('submit', async submit => {
  submit.preventDefault();
  if (busy || !connected) return;
  const scenario_ids = $$('#benchmark-scenarios input:checked').map(input => input.value);
  const algorithms = $$('#benchmark-algorithms input:checked').map(input => input.value);
  const seeds = [...new Set($('#benchmark-seeds').value.split(',').map(value => Number(value.trim())))];
  if (!scenario_ids.length || !algorithms.length || !seeds.length || seeds.some(seed => !Number.isSafeInteger(seed) || seed < 0)) {
    $('#notice-text').textContent = 'Select at least one scenario and strategy. Seeds must be non-negative whole numbers.';
    $('#notice').hidden = false;
    return;
  }
  pause();
  busy = true;
  clearError();
  controls();
  $('#run-benchmark').textContent = 'Running comparison…';
  $('#benchmark-results')?.setAttribute('aria-busy', 'true');
  try {
    const result = validateBenchmark(await request('/api/benchmark', { scenario_ids, algorithms, seeds }));
    benchmarkResults = result;
    view.benchmarks(result.results);
    announce(`Comparison complete. ${result.results.length} results returned.`);
  } catch (error) { fail(error); }
  finally { busy = false; $('#run-benchmark').innerHTML = `${icon('play')}Run comparison`; $('#benchmark-results')?.removeAttribute('aria-busy'); controls(); }
});

$('#export-state').addEventListener('click', () => { if (snapshot) download(`switchyard-${snapshot.scenario.id}-snapshot.json`, JSON.stringify(snapshot, null, 2)); });
$('#export-benchmark').addEventListener('click', () => { if (benchmarkResults) download('switchyard-benchmark.json', JSON.stringify(benchmarkResults, null, 2)); });
$('#export-route').addEventListener('click', () => {
  if (!snapshot || !sheetVehicle) return;
  const rows = sheetMode === 'remaining' ? [['stop', 'station', 'pickup', 'drop', 'projected_load', 'remaining_distance_km', 'edge_ids'], ...remainingRows(snapshot, sheetVehicle).map(row => [row.stop, row.station, row.pickup, row.drop, row.load, row.distance, row.edge_ids.join(' | ')])] : [['action', 'state', 'edge_id', 'from', 'to', 'station', 'service_id', 'start_minute', 'end_minute', 'actual_duration_minutes', 'entered_distance_km', 'pickup', 'drop', 'load_after'], ...executionRows(snapshot, sheetVehicle).map(row => [row.kind, row.state, row.edge_id, row.from, row.to, row.station, row.service_id, row.start, row.end, row.duration, row.distance, row.pickup, row.drop, row.load])];
  download(`switchyard-${sheetVehicle}-${sheetMode}.csv`, csv(rows), 'text/csv;charset=utf-8');
});

bootstrap();
