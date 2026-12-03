import test from 'node:test';
import assert from 'node:assert/strict';
import { createGeometry, vehiclePosition, movementFrames, positionAt, roadIds, incidentRoad } from '../geometry.js';
import { escapeHTML, csv, remainingRows, benchmarkRows, executionRows, operationSummary, inventoryStates } from '../format.js';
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
  const streets = {edges: [
    {id:'up', from:'a', to:'b', osm_way_id:'42'}, {id:'down', from:'b', to:'a', osm_way_id:'42'},
    {id:'parallel', from:'b', to:'a', osm_way_id:'88'}
  ]};
  assert.deepEqual(roadIds(streets, 'up', true), ['up','down']);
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

test('execution ledger pairs repeated traversals and keeps service in causal order', () => {
  const snapshot = { ...makeSnapshot(4), traffic: { n11_n21: 9 }, trace: [
    { type: 'enter', truck_id: 'van-01', edge_id: 'n11_n21', minute: 0 },
    { type: 'exit', truck_id: 'van-01', edge_id: 'n11_n21', minute: 2.5 },
    { type: 'service', truck_id: 'van-01', station_id: 's7', pickup: 0, drop: 2, minute: 2.5, id: 'served-1' },
    { type: 'enter', truck_id: 'van-02', edge_id: 'n11_n21', minute: 2.5 },
    { type: 'enter', truck_id: 'van-01', edge_id: 'n21_n11', minute: 2.5 },
    { type: 'exit', truck_id: 'van-01', edge_id: 'n21_n11', minute: 3.5 },
    { type: 'enter', truck_id: 'van-01', edge_id: 'n11_n21', minute: 3.5 },
  ] };
  const rows = executionRows(snapshot, 'van-01');
  assert.deepEqual(rows.map(row => [row.kind, row.start, row.end, row.duration, row.distance, row.load]), [
    ['road', 0, 2.5, 2.5, 1, 6], ['service', 2.5, 2.5, 0, 0, 4],
    ['road', 2.5, 3.5, 1, 1, 4], ['road', 3.5, undefined, undefined, 1, 4],
  ]);
  assert.equal(rows[1].service_id, 'served-1');
  assert.equal(rows[3].state, 'In progress');
  assert.equal(snapshot.trace.length, 7);
});

test('execution ledger never fabricates missing entry time or initial load', () => {
  const rows = executionRows({ ...state(3, {}, [{ type: 'exit', truck_id: 'van', edge_id: 'AB', minute: 3 }]) }, 'van');
  assert.equal(rows[0].start, undefined);
  assert.equal(rows[0].duration, undefined);
  assert.equal(rows[0].load, undefined);
  assert.equal(rows[0].state, 'Entry unavailable');
});

test('operation summary distinguishes live fleet, absolute projection and traffic', () => {
  const snapshot = { ...makeSnapshot(1), traffic: { n11_n21: 1.75 }, incidents: [{ latency_ms: 0 }] };
  assert.deepEqual(operationSummary(snapshot), { onboard: 12, active: 1, remainingMinutes: 27, trafficMin: 1, trafficMax: 1.75, trafficChanged: 1, eventLatency: 0 });
  assert.equal(operationSummary({ ...snapshot, status: 'incomplete' }).remainingMinutes, undefined);
  assert.equal(operationSummary({ ...snapshot, minute: 40 }).remainingMinutes, 0);
  assert.equal(operationSummary({ ...snapshot, metrics: {} }).remainingMinutes, undefined);
  assert.equal(operationSummary(makeSnapshot()).eventLatency, undefined);
});

test('inventory differentiates real shortage, balance, inaccessible and unresolved stock', () => {
  const snapshot = makeSnapshot();
  const normal = inventoryStates(snapshot);
  assert.equal(normal.get('s0').kind, 'deficit');
  assert.equal(normal.get('s0').delta, -6);
  assert.equal(normal.get('s1').kind, 'surplus');
  assert.equal(normal.get('s2').kind, 'balanced');
  const incomplete = inventoryStates({ ...snapshot, status: 'incomplete', closed: ['n10_n00', 'n01_n00'] });
  assert.equal(incomplete.get('s0').kind, 'inaccessible');
  assert.equal(incomplete.get('s1').kind, 'unresolved');
  assert.equal(incomplete.get('s2').kind, 'balanced');
});

test('inaccessible classification anchors an entered closed edge at its next junction', () => {
  const snapshot = { ...makeSnapshot(), status: 'incomplete', closed: cityFixture.edges.map(edge => edge.id) };
  const values = inventoryStates(snapshot);
  assert.equal(values.get('s6').kind, 'inaccessible');
  assert.equal(values.get('s7').kind, 'balanced');
  const entered = { ...snapshot, inventory: { ...snapshot.inventory, s7: 0 } };
  assert.equal(inventoryStates(entered).get('s7').kind, 'unresolved');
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
  assert.throws(() => validateSnapshot({ ...snapshot, vehicles: [{ ...snapshot.vehicles[0], destination_eta: '4' }] }), /snapshot/);
  assert.throws(() => validateSnapshot({ ...snapshot, metrics: { ...snapshot.metrics, traveled_km: -1 } }), /snapshot/);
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
