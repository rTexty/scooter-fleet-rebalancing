export async function request(path, body, fetcher = globalThis.fetch) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), path === '/api/benchmark' ? 120000 : 30000);
  try {
    const response = await fetcher(path, {
      method: body === undefined ? 'GET' : 'POST',
      headers: body === undefined ? { Accept: 'application/json' } : { Accept: 'application/json', 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: controller.signal,
      cache: 'no-store',
    });
    let data;
    try { data = await response.json(); }
    catch { throw new Error('The local service did not return JSON. Start the Switchyard server, then reconnect.'); }
    if (!response.ok) {
      const error = new Error(typeof data.error === 'string' ? data.error : `The local service returned HTTP ${response.status}.`);
      error.status = response.status;
      throw error;
    }
    return data;
  } catch (error) {
    if (error.name === 'AbortError') throw new Error('The local service took too long to respond. Playback is paused; reconnect before continuing.');
    if (error instanceof TypeError) throw new Error('Cannot reach the local service. Start the Switchyard server, then reconnect.');
    throw error;
  } finally { clearTimeout(timeout); }
}

export function validateSnapshot(value) {
  const arrays = ['vehicles', 'routes', 'trace', 'closed'];
  const scenarioArrays = ['nodes', 'edges', 'stations', 'trucks'];
  if (!value || !Number.isFinite(value.minute) || !value.scenario ||
      arrays.some(key => !Array.isArray(value[key])) ||
      scenarioArrays.some(key => !Array.isArray(value.scenario[key])) ||
      !value.inventory || typeof value.inventory !== 'object' || !value.metrics ||
      !['ready', 'running', 'complete', 'incomplete', 'late'].includes(value.status)) {
    throw new Error('The local service returned an invalid snapshot. Last confirmed state is preserved.');
  }
  if (!value.scenario.nodes.length || value.scenario.nodes.some(node => !node || typeof node.id !== 'string') ||
      value.scenario.edges.some(edge => !edge || typeof edge.id !== 'string' || typeof edge.from !== 'string' || typeof edge.to !== 'string')) {
    throw new Error('The local service returned an invalid network snapshot.');
  }
  validateDetails(value);
  return value;
}

export function validateBenchmark(value) {
  if (!value || !Array.isArray(value.results) || value.results.some(result => !object(result) || typeof result.scenario_id !== 'string' || typeof result.algorithm !== 'string' || !Number.isSafeInteger(result.seed) || !object(result.metrics) ||
    ['valid', 'complete', 'deadline_ok'].some(key => typeof result.metrics[key] !== 'boolean') || (result.metrics.errors !== undefined && !strings(result.metrics.errors)))) {
    throw new Error('The local service returned invalid benchmark results. Previous results are preserved.');
  }
  return value;
}

const object = value => Boolean(value && typeof value === 'object' && !Array.isArray(value));
const strings = value => Array.isArray(value) && value.every(item => typeof item === 'string');
const quantity = value => Number.isFinite(value) && value >= 0;
const routesValid = routes => Array.isArray(routes) && routes.every(route => object(route) && typeof route.truck_id === 'string' && Array.isArray(route.stops) && route.stops.every(stop => object(stop) && typeof stop.station_id === 'string' && quantity(stop.pickup) && quantity(stop.drop) && strings(stop.edge_ids)));

function validateDetails(value) {
  const fail = () => { throw new Error('The local service returned invalid snapshot details. Last confirmed state is preserved.'); };
  const scenario = value.scenario, nodes = new Set(scenario.nodes.map(node => node.id)), edges = new Set(scenario.edges.map(edge => edge.id));
  if (typeof scenario.id !== 'string' || typeof value.algorithm !== 'string' || !quantity(scenario.deadline_minutes) || !['morning', 'daytime', 'evening', 'night'].includes(scenario.period)) fail();
  if (scenario.edges.some(edge => !nodes.has(edge.from) || !nodes.has(edge.to) || !quantity(edge.distance_km) || !object(edge.travel_minutes) || !quantity(edge.travel_minutes[scenario.period]))) fail();
  if (scenario.stations.some(station => !object(station) || typeof station.id !== 'string' || !nodes.has(station.node_id) || !quantity(station.available) || !quantity(station.target) || !quantity(value.inventory[station.id]) || (station.name !== undefined && typeof station.name !== 'string'))) fail();
  if (scenario.trucks.some(truck => !object(truck) || typeof truck.id !== 'string' || !quantity(truck.capacity) || truck.capacity === 0)) fail();
  if (value.vehicles.some(vehicle => !object(vehicle) || typeof vehicle.id !== 'string' || !nodes.has(vehicle.node) || !quantity(vehicle.load) || !quantity(vehicle.progress) || vehicle.progress > 1 || (vehicle.edge_id !== null && !edges.has(vehicle.edge_id)))) fail();
  if (value.vehicles.some(vehicle => ['eta', 'destination_eta'].some(key => vehicle[key] != null && !quantity(vehicle[key]))) || (value.metrics.traveled_km !== undefined && !quantity(value.metrics.traveled_km))) fail();
  if (!routesValid(value.routes) || !strings(value.closed) || !object(value.metrics) || !object(value.inventory)) fail();
  if (value.traffic !== undefined && (!object(value.traffic) || Object.entries(value.traffic).some(([id, factor]) => !edges.has(id) || !Number.isFinite(factor) || factor <= 0))) fail();
  if (value.trace.some(item => !object(item) || !quantity(item.minute) || !['enter', 'exit', 'service', 'road'].includes(item.type) ||
    (['enter', 'exit'].includes(item.type) && (!edges.has(item.edge_id) || typeof item.truck_id !== 'string')) ||
    (item.type === 'service' && (typeof item.truck_id !== 'string' || typeof item.station_id !== 'string' || !quantity(item.pickup) || !quantity(item.drop))))) fail();
  const info = value.inspector;
  if (info !== undefined && (!object(info) || (info.history !== undefined && (!Array.isArray(info.history) || info.history.some(point => !object(point) || !quantity(point.iteration) || !quantity(point.distance_km)))) || (info.expanded !== undefined && !strings(info.expanded)))) fail();
  if (value.incidents !== undefined && (!Array.isArray(value.incidents) || value.incidents.some(incident => !object(incident) || !quantity(incident.minute) || !strings(incident.edge_ids) || (incident.old_routes !== undefined && !routesValid(incident.old_routes)) || (incident.new_routes !== undefined && !routesValid(incident.new_routes))))) fail();
}
