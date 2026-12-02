// Test-only protocol fixture. It checks frontend behavior, not solver correctness.
const times = { morning: 2, daytime: 2, evening: 3, night: 1.5 };
const names = ['West quay', 'Canal homes', 'Library', 'Market square', 'North gate', 'Foundry', 'Union square', 'Museum', 'East campus', 'Old town', 'River walk', 'Garden court', 'Central station', 'Civic center', 'Orchard', 'Depot court', 'Southbank', 'Harbor steps', 'Oak terrace', 'Transit hub', 'Park avenue', 'Willow court', 'Mill street', 'East quay', 'Hilltop'];
const nodes = Array.from({ length: 25 }, (_, index) => ({ id: `n${index % 5}${Math.floor(index / 5)}`, x_km: index % 5, y_km: Math.floor(index / 5) }));
const edgeId = (from, to) => `${from}_${to}`;
const edges = nodes.flatMap(node => nodes.filter(other => Math.abs(node.x_km - other.x_km) + Math.abs(node.y_km - other.y_km) === 1).map(other => ({ id: edgeId(node.id, other.id), from: node.id, to: other.id, distance_km: 1, travel_minutes: { ...times } })));
export const scenario = {
  version: 2, id: 'browser-fixture', title: 'Browser test fixture', period: 'morning', difficulty: 'test', deadline_minutes: 180, seed: 0, synthetic: true,
  nodes, edges,
  stations: nodes.map((node, index) => ({ id: `s${index}`, name: names[index], node_id: node.id, kind: ['residential', 'business', 'transit'][index % 3], available: 12 + index, target: 12 + index + [6, -6, 0, 0, -4][index % 5] })),
  trucks: ['n11', 'n42', 'n30', 'n03'].map((node, index) => ({ id: `van-0${index + 1}`, start_node_id: node, initial_load: [6, 4, 0, 2][index], capacity: 10 })),
  events: [],
};
export const catalog = { scenarios: [{ id: scenario.id, title: scenario.title, difficulty: 'test', period: 'morning' }], algorithms: ['greedy', 'hill', 'anneal'], default_scenario: scenario.id, default_algorithm: 'hill' };

export function makeSnapshot(minute = 0, options = {}) {
  const closed = options.closed ?? [], traffic = options.traffic ?? {}, algorithm = options.algorithm ?? 'hill';
  const detour = closed.includes('n21_n31');
  const itinerary = ['n11_n21', ...(detour ? ['n21_n22', 'n22_n32', 'n32_n31'] : ['n21_n31'])];
  const index = Math.min(Math.floor(minute / 2), itinerary.length);
  const current = edges.find(edge => edge.id === itinerary[index]);
  const serviced = index === itinerary.length;
  const inventory = Object.fromEntries(scenario.stations.map(station => [station.id, station.available + (serviced && station.id === 's8' ? 6 : 0)]));
  const trace = itinerary.flatMap((id, i) => [
    ...(i * 2 <= minute ? [{ type: 'enter', truck_id: 'van-01', edge_id: id, minute: i * 2 }] : []),
    ...((i + 1) * 2 <= minute ? [{ type: 'exit', truck_id: 'van-01', edge_id: id, minute: (i + 1) * 2 }] : []),
  ]);
  if (serviced) trace.push({ type: 'service', truck_id: 'van-01', station_id: 's8', pickup: 0, drop: 6, minute: itinerary.length * 2, id: 'service-1' });
  return {
    scenario: { ...scenario, period: options.period ?? 'morning' }, algorithm, minute, status: 'running', inventory,
    vehicles: [
      { id: 'van-01', node: current?.from ?? 'n31', load: serviced ? 0 : 6, edge_id: current?.id ?? null, progress: current ? (minute % 2) / 2 : 0, destination: serviced ? null : 's8', eta: serviced ? null : (index + 1) * 2, destination_eta: serviced ? null : itinerary.length * 2 },
      ...scenario.trucks.slice(1).map(truck => ({ id: truck.id, node: truck.start_node_id, load: truck.initial_load, edge_id: null, progress: 0, destination: null, eta: null, destination_eta: null })),
    ],
    routes: [
      { truck_id: 'van-01', stops: serviced ? [] : [{ station_id: 's8', pickup: 0, drop: 6, edge_ids: itinerary.slice(index + 1) }] },
      { truck_id: 'van-02', stops: [{ station_id: 's12', pickup: 0, drop: 4, edge_ids: ['n42_n32', 'n32_n22'] }] },
      { truck_id: 'van-03', stops: [{ station_id: 's1', pickup: 6, drop: 0, edge_ids: ['n30_n20', 'n20_n10'] }, { station_id: 's0', pickup: 0, drop: 6, edge_ids: ['n10_n00'] }] },
      { truck_id: 'van-04', stops: [{ station_id: 's20', pickup: 0, drop: 2, edge_ids: ['n03_n04'] }] },
    ], trace, closed, traffic,
    metrics: { distance_km: trace.filter(item => item.type === 'enter').length, traveled_km: Math.min(minute / 2, itinerary.length), makespan_minutes: Math.min(index + 1, itinerary.length) * 2, remaining: scenario.stations.reduce((sum, station) => sum + Math.max(0, station.target - inventory[station.id]), 0), balanced: scenario.stations.filter(station => inventory[station.id] === station.target).length, utilization: (serviced ? 6 : 12) / 40, deadline_ok: true, planned_distance_km: detour ? 14 : 12, planned_makespan_minutes: detour ? 32 : 28 },
    inspector: { algorithm, latency_ms: 8.4, unassigned: 0, expanded: ['n11', 'n21', 'n22', 'n32', 'n31'], history: [18.5, 16, 16, 14.4, 12].map((distance_km, iteration) => ({ iteration, distance_km, makespan_minutes: 30 - iteration, accepted: iteration !== 2 })) },
    incidents: options.incidents ?? [],
  };
}

export function makeResults(body) {
  return { results: body.scenario_ids.flatMap(scenario_id => body.seeds.flatMap(seed => body.algorithms.map((algorithm, index) => ({ scenario_id, algorithm, seed, runtime_ms: [2.4, 8.4, 20.1][index], replan_ms: 1.1, metrics: { valid: true, complete: index !== 0, deadline_ok: true, errors: [], distance_km: [10.5, 12, 12.4][index], makespan_minutes: [20, 28, 29][index], remaining: index === 0 ? 6 : 0 }, convergence: [], routes: [], trace: [] })))) };
}
