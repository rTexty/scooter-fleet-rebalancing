const lerp = (a, b, t) => ({ x: a.x + (b.x - a.x) * t, y: a.y + (b.y - a.y) * t });

export function createGeometry(scenario) {
  const schematic = scenario.nodes.some(node => !Number.isFinite(node.x_km) || !Number.isFinite(node.y_km));
  const raw = scenario.nodes.map((node, index) => ({ ...node,
    x: schematic ? Math.cos(index * Math.PI * 2 / scenario.nodes.length) : node.x_km,
    y: schematic ? Math.sin(index * Math.PI * 2 / scenario.nodes.length) : node.y_km,
  }));
  const xs = raw.map(node => node.x), ys = raw.map(node => node.y);
  const minX = Math.min(...xs), maxX = Math.max(...xs), minY = Math.min(...ys), maxY = Math.max(...ys);
  const scale = Math.min(780 / (maxX - minX || 1), 500 / (maxY - minY || 1));
  const nodes = new Map(raw.map(node => [node.id, { ...node,
    x: 500 + (node.x - (minX + maxX) / 2) * scale,
    y: 350 - (node.y - (minY + maxY) / 2) * scale,
  }]));
  const edges = new Map(scenario.edges.filter(edge => nodes.has(edge.from) && nodes.has(edge.to)).map(edge => [edge.id, edge]));
  return { nodes, edges, schematic, scale, width: 1000, height: 700, blocks: schematic ? [] : boundedFaces(nodes, edges) };
}

function boundedFaces(nodes, edges) {
  const neighbors = new Map([...nodes.keys()].map(id => [id, new Set()]));
  for (const edge of edges.values()) {
    if (edge.from === edge.to) continue;
    neighbors.get(edge.from).add(edge.to);
    neighbors.get(edge.to).add(edge.from);
  }
  const ordered = new Map([...neighbors].map(([id, near]) => [id, [...near].sort((a, b) => {
    const origin = nodes.get(id), aa = nodes.get(a), bb = nodes.get(b);
    return Math.atan2(aa.y - origin.y, aa.x - origin.x) - Math.atan2(bb.y - origin.y, bb.x - origin.x);
  })]));
  const visited = new Set(), faces = [];
  for (const [start, adjacent] of ordered) for (const next of adjacent) {
    if (visited.has(JSON.stringify([start, next]))) continue;
    let a = start, b = next;
    const face = [];
    for (let step = 0; step <= edges.size * 2; step++) {
      const key = JSON.stringify([a, b]);
      if (visited.has(key)) break;
      visited.add(key);
      face.push(nodes.get(a));
      const options = ordered.get(b), index = options.indexOf(a);
      [a, b] = [b, options[(index + options.length - 1) % options.length]];
      if (a === start && b === next) break;
    }
    const area = face.reduce((sum, p, i) => { const q = face[(i + 1) % face.length]; return sum + p.x * q.y - q.x * p.y; }, 0) / 2;
    if (a === start && b === next && area > 1 && new Set(face.map(point => point.id)).size === face.length) faces.push(face);
  }
  return faces;
}

export function vehiclePosition(vehicle, geometry) {
  if (!vehicle) return null;
  const edge = geometry.edges.get(vehicle.edge_id);
  if (edge && Number.isFinite(vehicle.progress)) return lerp(geometry.nodes.get(edge.from), geometry.nodes.get(edge.to), Math.max(0, Math.min(1, vehicle.progress)));
  const node = geometry.nodes.get(vehicle.node);
  return node ? { x: node.x, y: node.y } : null;
}

export function movementFrames(before, after, id, geometry) {
  const previous = before?.vehicles.find(vehicle => vehicle.id === id), current = after.vehicles.find(vehicle => vehicle.id === id);
  const end = vehiclePosition(current, geometry), start = vehiclePosition(previous, geometry);
  if (!end) return [];
  if (!start || after.minute <= before.minute || before.scenario.id !== after.scenario.id) return [{ ...end, t: 0 }];
  const elapsed = after.minute - before.minute;
  const transitions = after.trace.filter(item => item.truck_id === id && ['enter', 'exit'].includes(item.type) && item.minute <= after.minute &&
    (item.minute > before.minute || (item.minute === before.minute && item.type === 'enter' && !previous.edge_id && geometry.edges.get(item.edge_id)?.from === previous.node)));
  if (!transitions.length && (!previous.edge_id || previous.edge_id !== current.edge_id)) return [{ ...end, t: 0 }];
  const frames = [{ ...start, t: 0 }];
  for (const item of transitions) {
    const edge = geometry.edges.get(item.edge_id);
    if (!edge) return [{ ...end, t: 0 }];
    const node = geometry.nodes.get(item.type === 'enter' ? edge.from : edge.to);
    frames.push({ x: node.x, y: node.y, t: (item.minute - before.minute) / elapsed });
  }
  return [...frames, { ...end, t: 1 }];
}

export function positionAt(frames, t) {
  if (!frames.length) return null;
  for (let index = 1; index < frames.length; index++) {
    if (t <= frames[index].t) {
      const a = frames[index - 1], b = frames[index];
      return lerp(a, b, b.t === a.t ? 1 : Math.max(0, (t - a.t) / (b.t - a.t)));
    }
  }
  const last = frames.at(-1);
  return { x: last.x, y: last.y };
}

export function roadIds(scenario, id, both) {
  const road = scenario.edges.find(edge => edge.id === id);
  if (!road) return [];
  return [id, ...(both ? scenario.edges.filter(edge => edge.from === road.to && edge.to === road.from && edge.id !== id && (!road.osm_way_id || edge.osm_way_id === road.osm_way_id)).map(edge => edge.id) : [])];
}

export function incidentRoad(snapshot, random = false, sample = Math.random) {
  const open = snapshot.scenario.edges.filter(edge => !snapshot.closed.includes(edge.id));
  if (random) return open.length ? open[Math.min(open.length - 1, Math.floor(sample() * open.length))]?.id ?? null : null;
  const occupied = new Set(snapshot.vehicles.map(vehicle => vehicle.edge_id).filter(Boolean));
  const openIds = new Set(open.map(edge => edge.id));
  return snapshot.routes.flatMap(route => route.stops.flatMap(stop => stop.edge_ids)).find(id => openIds.has(id) && !occupied.has(id)) ?? null;
}

export function pathFor(ids, geometry) {
  return ids.map(id => {
    const edge = geometry.edges.get(id);
    if (!edge) return '';
    const a = geometry.nodes.get(edge.from), b = geometry.nodes.get(edge.to);
    return `M${a.x},${a.y}L${b.x},${b.y}`;
  }).join(' ');
}
