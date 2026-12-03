import { executionRows } from '../format.js';

const validPoint = p => Array.isArray(p) && p.length >= 2 && Number.isFinite(p[0]) && Number.isFinite(p[1]) && Math.abs(p[0]) <= 180 && Math.abs(p[1]) <= 85;
const same = (a, b) => a && b && Math.abs(a[0] - b[0]) < 1e-6 && Math.abs(a[1] - b[1]) < 1e-6;
const distance = (a, b) => Math.hypot((b[0] - a[0]) * Math.cos((a[1] + b[1]) * Math.PI / 360), b[1] - a[1]);

export function geographicNetwork(scenario) {
  const nodes = new Map(scenario.nodes.map(n => [n.id, [n.longitude, n.latitude]]));
  if ([...nodes.values()].some(p => !validPoint(p))) throw new Error('This scenario has no valid geographic coordinates. Load a geographic scenario.');
  const edges = new Map(scenario.edges.map(edge => {
    const path = edge.geometry;
    if (!Array.isArray(path) || path.length < 2 || path.some(p => !validPoint(p))) throw new Error('A geographic road has missing or invalid geometry.');
    if (!same(path[0], nodes.get(edge.from)) || !same(path.at(-1), nodes.get(edge.to))) throw new Error('Road geometry does not match its endpoints.');
    return [edge.id, { ...edge, path }];
  }));
  return { nodes, edges };
}

function fractions(path) {
  const lengths = path.slice(1).map((p, i) => distance(path[i], p));
  const total = lengths.reduce((sum, length) => sum + length, 0);
  let sum = 0;
  return [0, ...lengths.map(length => { sum += length; return total ? sum / total : 1; })];
}

export function pointOnPath(path, progress) {
  const stops = fractions(path), t = Math.min(1, Math.max(0, progress));
  for (let i = 1; i < path.length; i++) {
    if (t <= stops[i]) {
      const ratio = stops[i] === stops[i - 1] ? 1 : (t - stops[i - 1]) / (stops[i] - stops[i - 1]);
      return path[i - 1].map((value, dimension) => value + (path[i][dimension] - value) * ratio);
    }
  }
  return path.at(-1);
}

export function executedPaths(snapshot, network) {
  return snapshot.vehicles.flatMap(vehicle => executionRows(snapshot, vehicle.id).flatMap(row => {
    if (row.kind !== 'road' || !Number.isFinite(row.start)) return [];
    const edge = network.edges.get(row.edge_id);
    const end = row.end ?? (row.edge_id === vehicle.edge_id ? vehicle.eta : undefined);
    if (!edge || !Number.isFinite(end) || end < row.start) return [];
    return [{ truck_id: vehicle.id, edge_id: edge.id, path: edge.path, start: row.start, end,
      timestamps: fractions(edge.path).map(t => row.start + t * (end - row.start)) }];
  }));
}

export function vehicleCoordinate(snapshot, id, minute, network, paths = executedPaths(snapshot, network)) {
  const vehicle = snapshot.vehicles.find(v => v.id === id);
  if (!vehicle) return null;
  if (minute >= snapshot.minute) {
    const edge = network.edges.get(vehicle.edge_id);
    return edge ? pointOnPath(edge.path, vehicle.progress) : network.nodes.get(vehicle.node);
  }
  const legs = paths.filter(path => path.truck_id === id && path.start <= minute);
  const leg = legs.at(-1);
  if (leg) return pointOnPath(leg.path, leg.end === leg.start ? 1 : (minute - leg.start) / (leg.end - leg.start));
  return network.nodes.get(snapshot.scenario.trucks.find(v => v.id === id)?.start_node_id);
}

export function plannedPaths(snapshot, network) {
  return snapshot.vehicles.flatMap(vehicle => {
    const ids = [...(vehicle.edge_id ? [vehicle.edge_id] : []), ...(snapshot.routes.find(r => r.truck_id === vehicle.id)?.stops ?? []).flatMap(stop => stop.edge_ids)];
    return ids.flatMap(id => network.edges.has(id) ? [{ truck_id: vehicle.id, edge_id: id, path: network.edges.get(id).path }] : []);
  });
}
