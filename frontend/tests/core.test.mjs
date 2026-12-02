import test from 'node:test';
import assert from 'node:assert/strict';
import { createGeometry, vehiclePosition, movementFrames, positionAt, roadIds, incidentRoad } from '../geometry.js';
import { escapeHTML, csv, remainingRows, benchmarkRows } from '../format.js';
import { request, validateSnapshot, validateBenchmark } from '../api.js';
import { scenario as cityFixture, makeSnapshot, makeResults } from './fixture.mjs';

const scenario = {
  id: 'corner', nodes: [{ id: 'A', x_km: 0, y_km: 0 }, { id: 'B', x_km: 1, y_km: 0 }, { id: 'C', x_km: 1, y_km: 1 }, { id: 'D', x_km: 0, y_km: 1 }],
  edges: [['AB', 'A', 'B'], ['BA', 'B', 'A'], ['BC', 'B', 'C'], ['CD', 'C', 'D'], ['DA', 'D', 'A']].map(([id, from, to]) => ({ id, from, to, distance_km: 1 })),
  stations: [{ id: 'S', node_id: 'C', available: 2, target: 8 }], trucks: [{ id: 'van', capacity: 10 }],
};
const state = (minute, vehicle, trace = []) => ({ scenario, minute, vehicles: [{ id: 'van', node: 'A', load: 6, ...vehicle }], trace, routes: [], closed: [], traffic: {}, inventory: { S: 2 }, metrics: {}, inspector: {} });

test('geometry preserves coordinates and derives a real bounded block', () => {
  const geometry = createGeometry(scenario);
  assert.equal(geometry.schematic, false);
  assert.equal(geometry.blocks.length, 1);
  assert.equal(geometry.nodes.get('A').x, geometry.nodes.get('D').x);
  assert.equal(geometry.nodes.get('B').y, geometry.nodes.get('A').y);
});

test('missing coordinates are explicitly topology-only', () => {
  const geometry = createGeometry({ ...scenario, nodes: scenario.nodes.map(({ id }) => ({ id })) });
  assert.equal(geometry.schematic, true);
  assert.deepEqual(geometry.blocks, []);
});

test('city blocks are interior road faces, never the outer boundary', () => {
  const geometry = createGeometry(cityFixture);
  assert.equal(geometry.blocks.length, 16);
  assert.equal(geometry.blocks.every(block => block.length === 4), true);
});

test('closing an entered edge never changes the rendered current position', () => {
  const geometry = createGeometry(scenario);
  const vehicle = { node: 'A', edge_id: 'AB', progress: 0.6 };
  const position = vehiclePosition(vehicle, geometry);
  assert.equal(position.x, geometry.nodes.get('A').x + (geometry.nodes.get('B').x - geometry.nodes.get('A').x) * 0.6);
  assert.equal(position.y, geometry.nodes.get('A').y);
  assert.deepEqual(roadIds(scenario, 'AB', true), ['AB', 'BA']);
  assert.deepEqual(roadIds(scenario, 'AB', false), ['AB']);
});

test('motion crosses junctions instead of cutting a corner between snapshots', () => {
  const geometry = createGeometry(scenario);
  const before = state(0, { edge_id: 'AB', progress: 0.5 });
  const after = state(2, { node: 'B', edge_id: 'BC', progress: 0.5 }, [
    { type: 'exit', truck_id: 'van', edge_id: 'AB', minute: 1 },
    { type: 'enter', truck_id: 'van', edge_id: 'BC', minute: 1 },
  ]);
  const frames = movementFrames(before, after, 'van', geometry);
  assert.deepEqual(positionAt(frames, 0.5), { x: geometry.nodes.get('B').x, y: geometry.nodes.get('B').y });
  assert.equal(positionAt(frames, 0.25).y, geometry.nodes.get('B').y);
  assert.equal(positionAt(frames, 0.75).x, geometry.nodes.get('B').x);
});

test('unknown position does not fall back to a fake zero coordinate', () => {
  assert.equal(vehiclePosition({ node: 'missing', edge_id: null }, createGeometry(scenario)), null);
});

test('a first edge entered at the step boundary animates from the actual junction', () => {
  const geometry = createGeometry(scenario);
  const before = state(0, { node: 'A', edge_id: null, progress: 0 });
  const after = state(1, { node: 'A', edge_id: 'AB', progress: 0.5 }, [{ type: 'enter', truck_id: 'van', edge_id: 'AB', minute: 0 }]);
  const position = positionAt(movementFrames(before, after, 'van', geometry), 0.5);
  assert.equal(position.x, geometry.nodes.get('A').x + (geometry.nodes.get('B').x - geometry.nodes.get('A').x) * 0.25);
});

test('missing traversal evidence never produces a diagonal animation', () => {
  const frames = movementFrames(state(0, { node: 'A', edge_id: null }), state(3, { node: 'C', edge_id: null }), 'van', createGeometry(scenario));
  assert.equal(frames.length, 1);
});

test('incident shortcuts select actual open roads and avoid entered edges for the planned incident', () => {
  const snapshot = { ...state(1, { edge_id: 'AB' }), closed: ['BA'], routes: [{ truck_id: 'van', stops: [{ edge_ids: ['AB', 'BC'] }] }] };
  assert.equal(incidentRoad(snapshot), 'BC');
  assert.equal(incidentRoad(snapshot, true, () => 0), 'AB');
  assert.equal(incidentRoad({ ...snapshot, closed: scenario.edges.map(edge => edge.id) }), null);
  assert.equal(incidentRoad({ ...snapshot, closed: scenario.edges.map(edge => edge.id) }, true), null);
});

test('remaining sheet starts from the actual onboard load', () => {
  const snapshot = { ...state(1, {}), routes: [{ truck_id: 'van', stops: [{ station_id: 'S', pickup: 0, drop: 6, edge_ids: ['BC'] }] }] };
  assert.deepEqual(remainingRows(snapshot, 'van')[0], { stop: 1, station: 'S', pickup: 0, drop: 6, load: 0, distance: 1, edge_ids: ['BC'] });
});

test('HTML and CSV exports keep hostile content inert', () => {
  assert.equal(escapeHTML('<img src=x onerror="x">'), '&lt;img src=x onerror=&quot;x&quot;&gt;');
  assert.equal(csv([['name', 'load'], ['=SUM(A1)', -6], ['a,"b"', 0]]), 'name,load\r\n\'=SUM(A1),-6\r\n"a,""b""",0');
});

test('benchmark rows retain incomplete and invalid outcomes and zero values', () => {
  const rows = benchmarkRows([{ scenario_id: 'S', algorithm: 'greedy', seed: 0, runtime_ms: 0, metrics: { distance_km: 0, makespan_minutes: 0, remaining: 6, valid: false, complete: false, deadline_ok: true } }]);
  assert.equal(rows[0].distance, 0);
  assert.equal(rows[0].status, 'Invalid');
  assert.equal(rows[0].remaining, 6);
});

test('API surfaces HTTP and malformed response errors', async () => {
  await assert.rejects(request('/api/state', undefined, async () => new Response('{"error":"Road not found"}', { status: 400 })), /Road not found/);
  await assert.rejects(request('/api/state', undefined, async () => new Response('<html>server absent</html>', { status: 200 })), /JSON/);
  assert.throws(() => validateSnapshot({}), /snapshot/);
});

test('API validates nested routes, geometry and actual inventory before accepting state', () => {
  const snapshot = makeSnapshot();
  assert.equal(validateSnapshot(snapshot), snapshot);
  assert.throws(() => validateSnapshot({ ...snapshot, routes: [{ truck_id: 'van-01', stops: [{ edge_ids: null }] }] }), /snapshot/);
  assert.throws(() => validateSnapshot({ ...snapshot, inventory: {} }), /snapshot/);
  assert.throws(() => validateSnapshot({ ...snapshot, vehicles: [{ ...snapshot.vehicles[0], progress: 2 }] }), /snapshot/);
  assert.throws(() => validateSnapshot({ ...snapshot, inspector: { history: {} } }), /snapshot/);
  assert.throws(() => validateSnapshot({ ...snapshot, incidents: [{ minute: 1, edge_ids: [] , new_routes: {} }] }), /snapshot/);
});

test('API serializes writes and explains network interruptions', async () => {
  let observed;
  const result = await request('/api/event', { kind: 'close', edge_ids: ['AB'] }, async (path, options) => { observed = { path, options }; return new Response('{"ok":true}'); });
  assert.equal(result.ok, true);
  assert.equal(observed.options.method, 'POST');
  assert.deepEqual(JSON.parse(observed.options.body), { kind: 'close', edge_ids: ['AB'] });
  await assert.rejects(request('/api/state', undefined, async () => { throw new TypeError('fetch failed'); }), /Cannot reach/);
  await assert.rejects(request('/api/state', undefined, async () => { throw new DOMException('aborted', 'AbortError'); }), /too long/);
});

test('benchmark responses are checked before replacing exportable results', () => {
  const results = makeResults({ scenario_ids: ['test'], algorithms: ['greedy'], seeds: [0] });
  assert.equal(validateBenchmark(results), results);
  assert.throws(() => validateBenchmark({ results: [null] }), /benchmark/);
  assert.throws(() => validateBenchmark({ results: [{ ...results.results[0], metrics: { ...results.results[0].metrics, errors: 'wrong shape' } }] }), /benchmark/);
});
