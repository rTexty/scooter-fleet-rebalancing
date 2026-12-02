export const COLORS = ['#5055d8', '#c2582b', '#087f8c', '#9c4a99', '#34764a', '#8f631b', '#3d71b9', '#ad4261'];
export const ALGORITHMS = { greedy: 'Greedy', hill: 'Hill climbing', anneal: 'Simulated annealing' };
export const PERIODS = { morning: 'Morning', daytime: 'Daytime', evening: 'Evening', night: 'Night' };
export const escapeHTML = value => String(value ?? '').replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]));
export const number = (value, digits = 0) => Number.isFinite(value) ? new Intl.NumberFormat('en', { maximumFractionDigits: digits }).format(value) : '—';
export const signed = (value, digits = 0) => Number.isFinite(value) ? `${value > 0 ? '+' : ''}${number(value, digits)}` : '—';
export const colorFor = (snapshot, id) => COLORS[Math.max(0, snapshot.scenario.trucks.findIndex(truck => truck.id === id)) % COLORS.length];
export const labelFor = id => String(id).replaceAll('_', ' ');
export const stationName = (snapshot, id) => snapshot.scenario.stations.find(station => station.id === id)?.name || id;

export function csv(rows) {
  return rows.map(row => row.map(value => {
    let text = String(value ?? '');
    if (typeof value === 'string' && /^[\s]*[=+@-]/.test(text)) text = `'${text}`;
    return /[",\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
  }).join(',')).join('\r\n');
}

export function download(name, contents, type = 'application/json') {
  const url = URL.createObjectURL(new Blob([contents], { type }));
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = name.replace(/[^\w.-]/g, '_');
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function remainingRows(snapshot, truckId) {
  let load = snapshot.vehicles.find(vehicle => vehicle.id === truckId)?.load;
  const edges = new Map(snapshot.scenario.edges.map(edge => [edge.id, edge]));
  return (snapshot.routes.find(route => route.truck_id === truckId)?.stops ?? []).map((stop, index) => {
    load = Number.isFinite(load) ? load + stop.pickup - stop.drop : undefined;
    const distances = stop.edge_ids.map(id => edges.get(id)?.distance_km);
    return { stop: index + 1, station: stop.station_id, pickup: stop.pickup, drop: stop.drop, load,
      distance: distances.every(Number.isFinite) ? distances.reduce((sum, distance) => sum + distance, 0) : undefined, edge_ids: stop.edge_ids };
  });
}

export function benchmarkRows(results) {
  return results.map(result => ({
    scenario: result.scenario_id, algorithm: result.algorithm, seed: result.seed,
    distance: result.metrics?.distance_km, duration: result.metrics?.makespan_minutes,
    remaining: result.metrics?.remaining, runtime: result.runtime_ms,
    status: !result.metrics?.valid ? 'Invalid' : !result.metrics?.complete ? 'Incomplete' : !result.metrics?.deadline_ok ? 'Late' : 'Complete',
    errors: result.metrics?.errors ?? [],
  }));
}

export function icon(name, size = 18) {
  const paths = {
    play: '<path d="m8 5 11 7-11 7z"/>', pause: '<path d="M8 5v14M16 5v14"/>',
    step: '<path d="m5 5 10 7-10 7zM19 5v14"/>', reset: '<path d="M4 10a8 8 0 1 1 1 7M4 4v6h6"/>',
    map: '<path d="m3 5 6-2 6 2 6-2v16l-6 2-6-2-6 2zM9 3v16M15 5v16"/>',
    chart: '<path d="M4 4v16h16M8 15v-4M13 15V7M18 15v-6"/>',
    truck: '<path d="M3 6h11v11H3zM14 10h4l3 4v3h-7"/><circle cx="7" cy="18" r="2"/><circle cx="18" cy="18" r="2"/>',
    download: '<path d="M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5"/>',
    fit: '<path d="M8 3H3v5M16 3h5v5M3 16v5h5M21 16v5h-5"/>',
    plus: '<path d="M12 5v14M5 12h14"/>', minus: '<path d="M5 12h14"/>',
    search: '<circle cx="10" cy="10" r="6"/><path d="m15 15 5 5"/>',
    close: '<path d="m6 6 12 12M6 18 18 6"/>', info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7v1"/>',
    arrow: '<path d="M5 12h14m-5-5 5 5-5 5"/>', code: '<path d="m8 6-6 6 6 6m8-12 6 6-6 6m-3-15-2 18"/>',
  };
  return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[name] ?? paths.info}</svg>`;
}
