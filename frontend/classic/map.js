import { Map as GLMap, Marker, NavigationControl } from '../vendor/maplibre/maplibre-gl.mjs';
import { createGeometry, vehiclePosition, movementFrames, positionAt } from '../geometry.js';
import { escapeHTML as esc, colorFor, number, signed, stationName, inventoryStates, icon } from '../format.js';

const collection = features => ({ type: 'FeatureCollection', features });
const feature = (type, coordinates, properties = {}) => ({ type: 'Feature', properties, geometry: { type, coordinates } });
// Local scenario coordinates are projected around a neutral origin, never onto a claimed real city.
const coordinate = point => [(point.x - 500) / 10000, (350 - point.y) / 10000];

export class NetworkMap {
  constructor(container, onSelect) {
    this.container = container;
    this.onSelect = onSelect;
    this.markers = [];
    this.vehiclesById = new Map();
    this.ready = false;
    try {
    this.map = new GLMap({ container, style: { version: 8, sources: {}, layers: [{ id: 'ground', type: 'background', paint: { 'background-color': '#0c1116' } }] }, center: [0, 0], zoom: 13, pitch: 0, bearing: 0, maxPitch: 60, attributionControl: false, renderWorldCopies: false });
    } catch {
      document.querySelector('#map-empty').innerHTML = '<h3>Map graphics unavailable</h3><p>This map needs WebGL. Enable browser graphics acceleration or use a WebGL-capable browser. The service data and exports remain available.</p>';
      return;
    }
    this.map.addControl(new NavigationControl({ visualizePitch: true }), 'top-right');
    this.map.on('load', () => { this.ready = true; if (this.snapshot) this.render(this.snapshot, this.selection, this.expanded); });
    this.map.on('error', event => { document.querySelector('#map-description').textContent = `Map rendering error: ${event.error?.message ?? 'unknown error'}`; });
    this.map.on('click', event => {
      if (!this.map.getLayer('roads-hit')) return;
      const road = this.map.queryRenderedFeatures(event.point, { layers: ['roads-hit'] })[0];
      if (road) onSelect({ type: 'road', id: road.properties.id });
    });
    this.map.on('mousemove', event => {
      if (this.map.getLayer('roads-hit')) this.map.getCanvas().style.cursor = this.map.queryRenderedFeatures(event.point, { layers: ['roads-hit'] }).length ? 'pointer' : '';
    });
    this.map.on('move', () => { this.container.dataset.zoom = String(this.map.getZoom()); this.updateLabels(); });
    this.map.on('idle', () => { this.updateLabels(); this.container.dataset.ready = 'true'; });
    this.map.on('movestart', () => { this.container.dataset.ready = 'false'; });
    new ResizeObserver(() => { this.container.dataset.ready = 'false'; this.map.resize(); this.fit(); this.map.triggerRepaint(); }).observe(container);
    document.querySelector('#tilt-map').addEventListener('click', () => {
      const tilted = this.map.getPitch() > 5;
      this.map.easeTo({ pitch: tilted ? 0 : 45, bearing: tilted ? 0 : -18, duration: this.duration(550) });
      document.querySelector('#tilt-map').setAttribute('aria-pressed', String(!tilted));
    });
  }

  duration(value) { return matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : value; }
  viewport(multiplier) { if (multiplier && this.map) this.map.zoomTo(this.map.getZoom() + Math.log2(multiplier), { duration: this.duration(250) }); }
  fit() {
    if (!this.geometry || !this.ready) return;
    const coords = [...this.geometry.nodes.values()].map(coordinate);
    const mobile = innerWidth < 760, focus = document.documentElement.classList.contains('focus-map');
    this.map.fitBounds([[Math.min(...coords.map(p => p[0])), Math.min(...coords.map(p => p[1]))], [Math.max(...coords.map(p => p[0])), Math.max(...coords.map(p => p[1]))]], { padding: { left: mobile || focus ? 45 : innerWidth < 1101 ? 320 : 365, right: mobile || focus ? 45 : innerWidth < 1101 ? 290 : 345, top: mobile ? 210 : 120, bottom: mobile ? 165 : 145 }, maxZoom: 16, duration: 0 });
  }

  source(id, features) {
    const data = collection(features);
    if (this.map.getSource(id)) this.map.getSource(id).setData(data);
    else this.map.addSource(id, { type: 'geojson', data });
  }

  layer(id, type, source, paint, layout = {}) {
    if (!this.map.getLayer(id)) this.map.addLayer({ id, type, source, paint, layout });
  }

  render(snapshot, selection, expanded = false) {
    this.finishAnimation();
    const changed = this.snapshot?.scenario.id !== snapshot.scenario.id || !this.geometry;
    this.snapshot = snapshot; this.selection = selection; this.expanded = expanded;
    if (!this.ready) return;
    this.container.dataset.ready = 'false';
    this.geometry = createGeometry(snapshot.scenario);
    const g = this.geometry;
    const roads = snapshot.scenario.edges.map(edge => feature('LineString', [coordinate(g.nodes.get(edge.from)), coordinate(g.nodes.get(edge.to))], { id: edge.id }));
    const blocks = g.blocks.map(points => {
      const center = { x: points.reduce((sum, p) => sum + p.x, 0) / points.length, y: points.reduce((sum, p) => sum + p.y, 0) / points.length };
      const ring = points.map(p => coordinate({ x: p.x + (center.x - p.x) * .07, y: p.y + (center.y - p.y) * .07 }));
      return feature('Polygon', [[...ring, ring[0]]]);
    });
    this.source('blocks', blocks);
    this.layer('blocks-fill', 'fill', 'blocks', { 'fill-color': '#10171d', 'fill-outline-color': '#1b252e' });
    this.source('roads', roads);
    this.layer('roads-casing', 'line', 'roads', { 'line-color': '#29333f', 'line-width': 5 }, { 'line-cap': 'round', 'line-join': 'round' });
    this.layer('roads-surface', 'line', 'roads', { 'line-color': '#535e6c', 'line-width': 1.4 }, { 'line-cap': 'round', 'line-join': 'round' });
    const path = ids => ids.filter(id => g.edges.has(id)).map(id => roads.find(road => road.properties.id === id));
    this.source('traffic', path(Object.keys(snapshot.traffic ?? {}).filter(id => snapshot.traffic[id] !== 1)));
    this.layer('traffic-lines', 'line', 'traffic', { 'line-color': '#ffbd69', 'line-width': 4, 'line-opacity': .75 });
    const routes = snapshot.vehicles.flatMap(vehicle => {
      const ids = [...(vehicle.edge_id ? [vehicle.edge_id] : []), ...(snapshot.routes.find(route => route.truck_id === vehicle.id)?.stops ?? []).flatMap(stop => stop.edge_ids)];
      return path(ids).map(road => ({ ...road, properties: { ...road.properties, color: colorFor(snapshot, vehicle.id), opacity: selection?.type === 'vehicle' && selection.id !== vehicle.id ? .25 : 1 } }));
    });
    this.source('routes', routes);
    this.layer('routes-border', 'line', 'routes', { 'line-color': '#0c1116', 'line-width': 5, 'line-opacity': ['get', 'opacity'] }, { 'line-cap': 'round' });
    this.layer('routes-color', 'line', 'routes', { 'line-color': ['get', 'color'], 'line-width': 2.2, 'line-opacity': ['get', 'opacity'], 'line-offset': 1.2 }, { 'line-cap': 'round', 'line-join': 'round' });
    this.source('closed', path(snapshot.closed));
    this.layer('closed-lines', 'line', 'closed', { 'line-color': '#ff7975', 'line-width': 6, 'line-dasharray': [1.5, 1.5] });
    this.source('selected', selection?.type === 'road' ? path([selection.id]) : []);
    this.layer('selected-road', 'line', 'selected', { 'line-color': '#fff', 'line-width': 2, 'line-gap-width': 14 });
    this.source('expanded', expanded ? (snapshot.inspector?.expanded ?? []).filter(id => g.nodes.has(id)).map(id => feature('Point', coordinate(g.nodes.get(id)))) : []);
    this.layer('expanded-nodes', 'circle', 'expanded', { 'circle-radius': 18, 'circle-color': '#c3d4ff', 'circle-opacity': .2 });
    this.layer('roads-hit', 'line', 'roads', { 'line-color': '#fff', 'line-width': 22, 'line-opacity': 0 });
    this.renderMarkers(snapshot, selection);
    document.querySelector('#map-empty').hidden = true;
    document.querySelector('#map-title').textContent = snapshot.scenario.title ?? snapshot.scenario.id;
    document.querySelector('#map-description').textContent = `${snapshot.scenario.nodes.length} junctions · ${snapshot.scenario.edges.length} directed roads · ${g.schematic ? 'topology only' : 'local scenario coordinates'}`;
    document.querySelector('#scale').hidden = true;
    this.container.dataset.renderer = 'maplibre';
    this.container.dataset.blocks = blocks.length;
    if (changed) this.fit();
    this.updateLabels();
  }

  marker(element, point) {
    const marker = new Marker({ element, anchor: 'center' }).setLngLat(coordinate(point)).addTo(this.map);
    this.markers.push(marker);
    return marker;
  }

  renderMarkers(snapshot, selection) {
    this.markers.forEach(marker => marker.remove()); this.markers = []; this.vehiclesById.clear();
    const inventory = inventoryStates(snapshot);
    for (const kind of ['inaccessible', 'unresolved']) document.querySelector(`#${kind}-legend`).hidden = ![...inventory.values()].some(value => value.kind === kind);
    for (const station of snapshot.scenario.stations) {
      const { delta, kind, label } = inventory.get(station.id), name = stationName(snapshot, station.id);
      const button = document.createElement('button');
      button.className = `station-marker ${kind} ${selection?.id === station.id ? 'selected' : ''}`;
      button.dataset.id = station.id;
      button.setAttribute('aria-label', `Station ${name}, ${label}, ${snapshot.inventory[station.id]} scooters, target ${station.target}`);
      button.innerHTML = `<span class="station-ring">${kind === 'inaccessible' ? '×' : kind === 'unresolved' ? '!' : delta === 0 ? '✓' : signed(delta)}</span><span class="station-label">${esc(name)}</span>`;
      button.addEventListener('click', event => { event.stopPropagation(); this.onSelect({ type: 'station', id: station.id }); });
      this.marker(button, this.geometry.nodes.get(station.node_id));
    }
    snapshot.vehicles.forEach((vehicle, index) => {
      const point = vehiclePosition(vehicle, this.geometry);
      if (!point) return;
      const button = document.createElement('button');
      button.className = `truck-marker ${selection?.id === vehicle.id ? 'selected' : ''}`;
      button.dataset.id = vehicle.id;
      button.style.setProperty('--fleet-color', colorFor(snapshot, vehicle.id));
      button.setAttribute('aria-label', `Vehicle ${vehicle.id}, load ${vehicle.load}`);
      button.innerHTML = `<span class="truck-symbol">${icon('truck', 19)}<b>${index + 1}</b></span><span class="truck-load">${number(vehicle.load)} / ${snapshot.scenario.trucks.find(truck => truck.id === vehicle.id)?.capacity}</span>`;
      button.addEventListener('click', event => { event.stopPropagation(); this.onSelect({ type: 'vehicle', id: vehicle.id }); });
      this.vehiclesById.set(vehicle.id, this.marker(button, point));
    });
  }

  updateLabels() {
    const viewport = this.container.getBoundingClientRect();
    const boxes = [...this.container.querySelectorAll('.truck-marker')].map(element => {
      const box = element.getBoundingClientRect();
      return { left: box.left - 6, right: box.right + 6, top: box.top, bottom: box.bottom + 25 };
    });
    for (const panel of document.querySelectorAll('.command-panel, .inspector, .map-heading, .workspace-tools, .incident-tools, .playback')) {
      const box = panel.getBoundingClientRect();
      if (box.width && box.height) boxes.push(box);
    }
    for (const label of this.container.querySelectorAll('.station-label')) {
      label.style.visibility = '';
      const box = label.getBoundingClientRect();
      if (box.left < viewport.left + 8 || box.right > viewport.right - 8 || box.top < viewport.top + 8 || box.bottom > viewport.bottom - 8 || boxes.some(other => box.left < other.right + 8 && box.right + 8 > other.left && box.top < other.bottom + 5 && box.bottom + 5 > other.top)) label.style.visibility = 'hidden';
      else boxes.push(box);
    }
  }

  animate(before, after, duration) {
    if (!this.ready || !before || !this.duration(duration)) return Promise.resolve();
    const frames = after.vehicles.map(vehicle => ({ id: vehicle.id, frames: movementFrames(before, after, vehicle.id, this.geometry) }));
    return new Promise(resolve => {
      const started = performance.now();
      const tick = now => {
        const t = Math.min(1, (now - started) / duration);
        for (const item of frames) { const point = positionAt(item.frames, t); if (point) this.vehiclesById.get(item.id)?.setLngLat(coordinate(point)); }
        if (t < 1) this.animation.frame = requestAnimationFrame(tick);
        else { this.animation = null; resolve(); }
      };
      this.animation = { frame: requestAnimationFrame(tick), resolve };
    });
  }

  finishAnimation() {
    if (!this.animation) return;
    cancelAnimationFrame(this.animation.frame);
    this.animation.resolve(); this.animation = null;
    if (this.snapshot && this.geometry) for (const vehicle of this.snapshot.vehicles) { const point = vehiclePosition(vehicle, this.geometry); if (point) this.vehiclesById.get(vehicle.id)?.setLngLat(coordinate(point)); }
  }
}
