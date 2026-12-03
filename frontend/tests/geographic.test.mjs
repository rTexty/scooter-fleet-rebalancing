import assert from 'node:assert/strict';
import { test } from 'node:test';
import { geographicNetwork, pointOnPath, executedPaths, vehicleCoordinate, plannedPaths } from '../map-demo/geographic.js';

const scenario = {
  id: 'test', nodes: [{ id: 'a', longitude: -74, latitude: 40 }, { id: 'b', longitude: -73.999, latitude: 40.001 }],
  edges: [{ id: 'ab', from: 'a', to: 'b', geometry: [[-74, 40], [-74, 40.001], [-73.999, 40.001]], distance_km: 0.2 }],
  trucks: [{ id: 'v', start_node_id: 'a', initial_load: 6 }],
};
const snapshot = {
  scenario, minute: 2, closed: ['ab'],
  vehicles: [{ id: 'v', node: 'a', edge_id: 'ab', eta: 4, progress: .5, load: 6 }],
  routes: [{ truck_id: 'v', stops: [{ edge_ids: [] }] }],
  trace: [{ type: 'enter', truck_id: 'v', edge_id: 'ab', minute: 0 }],
};

test('requires geographic coordinates and road endpoints, never maps local kilometers onto a city', () => {
  assert.throws(() => geographicNetwork({ ...scenario, nodes: [{ id: 'a', x_km: 1, y_km: 2 }] }), /geographic/);
  assert.throws(() => geographicNetwork({ ...scenario, edges: [{ ...scenario.edges[0], geometry: [[0, 0], [1, 1]] }] }), /endpoints/);
  assert.throws(() => geographicNetwork({ ...scenario, nodes: [{ id: 'a', longitude: 200, latitude: 40 }] }), /geographic/);
});

test('movement follows a bent road by traveled distance rather than cutting across the block', () => {
  const path = scenario.edges[0].geometry;
  const point = pointOnPath(path, .5);
  assert.equal(point[0], -74);
  assert.ok(point[1] > 40.0008 && point[1] < 40.001);
  assert.deepEqual(pointOnPath(path, 1), [-73.999, 40.001]);
  assert.deepEqual(pointOnPath(path, 0), [-74, 40]);
});

test('entered closed edge retains committed timing and exact vehicle position', () => {
  const network = geographicNetwork(scenario);
  const paths = executedPaths(snapshot, network);
  assert.equal(paths[0].timestamps[0], 0);
  assert.equal(paths[0].timestamps.at(-1), 4);
  assert.deepEqual(vehicleCoordinate(snapshot, 'v', 2, network), pointOnPath(scenario.edges[0].geometry, .5));
  assert.deepEqual(vehicleCoordinate({ ...snapshot, closed: [] }, 'v', 2, network), vehicleCoordinate(snapshot, 'v', 2, network));
  assert.equal(plannedPaths(snapshot, network).length, 1, 'occupied edge stays visible even when closed');
});

test('trace pairs repeated roads, includes waiting, and ignores future service paths', () => {
  const done = { ...snapshot, minute: 7, vehicles: [{ id: 'v', node: 'b', edge_id: null, progress: 0 }], trace: [
    ...snapshot.trace, { type: 'exit', truck_id: 'v', edge_id: 'ab', minute: 4 },
    { type: 'enter', truck_id: 'v', edge_id: 'ab', minute: 5 }, { type: 'exit', truck_id: 'v', edge_id: 'ab', minute: 7 },
  ] };
  const network = geographicNetwork(scenario), paths = executedPaths(done, network);
  assert.equal(paths.length, 2);
  assert.deepEqual(paths.map(path => [path.timestamps[0], path.timestamps.at(-1)]), [[0, 4], [5, 7]]);
  assert.deepEqual(vehicleCoordinate(done, 'v', 4.5, network), [-73.999, 40.001]);
  assert.deepEqual(vehicleCoordinate(done, 'v', 6, network), pointOnPath(scenario.edges[0].geometry, .5));
  assert.deepEqual(vehicleCoordinate(done, 'v', 7, network), [-73.999, 40.001]);
});
