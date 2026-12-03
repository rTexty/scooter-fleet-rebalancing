import { Map as GLMap, Marker, NavigationControl } from '../vendor/maplibre/maplibre-gl.mjs';
import { colorFor, inventoryStates } from '../format.js';
import { geographicNetwork, executedPaths, vehicleCoordinate, plannedPaths } from './geographic.js';
import { scooterSymbol, truckSymbol } from './map-symbols.js';

const rgb = hex => [1, 3, 5].map(start => parseInt(hex.slice(start, start + 2), 16));

export class FleetMap {
  constructor(container, select, onError) {
    this.select = select;
    this.markers = new Map();
    this.draftMarkers = new Map();
    this.frame = null;
    this.map = new GLMap({ container, style: 'https://tiles.openfreemap.org/styles/dark',
      center: [-74.006, 40.7115], zoom: 15.6, pitch: 45, bearing: 0, antialias: true, renderWorldCopies: false, attributionControl: { compact: true } });
    this.map.addControl(new NavigationControl({ visualizePitch: true }), 'top-right');
    this.map.on('move', () => this.positionVehicles(this.minute));
    this.map.on('click', event => {
      if (this.onPlace) { this.onPlace(event.lngLat.toArray()); return; }
      if (!this.map.getLayer('simulation-roads-hit')) return;
      const road = this.map.queryRenderedFeatures(event.point, { layers: ['simulation-roads-hit'] })[0];
      if (road) this.select({ type: 'road', id: road.properties.id });
    });
    this.map.on('mousemove', event => {
      if (this.onPlace) { this.map.getCanvas().style.cursor = 'crosshair'; return; }
      if (this.map.getLayer('simulation-roads-hit')) this.map.getCanvas().style.cursor = this.map.queryRenderedFeatures(event.point, { layers: ['simulation-roads-hit'] }).length ? 'pointer' : '';
    });
    this.map.on('error', () => onError('Map tiles could not load. Check the connection and reload the map.'));
    this.map.on('webglcontextlost', () => { this.failed = true; this.finish(); this.onFailure?.(); onError('Map graphics were interrupted. Reload the page.'); });
    this.ready = new Promise((resolve, reject) => {
      const timeout = setTimeout(() => reject(new Error('Map loading timed out. Check the connection and reload.')), 30000);
      this.map.once('load', () => { clearTimeout(timeout); resolve(); });
    });
  }

  async initialize() {
    await this.ready;
    for (const layer of this.map.getStyle().layers) {
      if (layer['source-layer'] === 'building') this.map.setLayoutProperty(layer.id, 'visibility', 'none');
    }
    const { MapLibreOverlay, PathStyleExtension } = globalThis.deck;
    this.dashes = new PathStyleExtension({ dash: true, highPrecisionDash: true });
    this.overlay = new MapLibreOverlay({ interleaved: true,
      onError: () => { this.failed = true; this.finish(); this.onFailure?.(); },
    });
    this.map.addControl(this.overlay);
  }

  set(snapshot, selection, minute = snapshot.minute) {
    this.finish();
    const changed = this.snapshot?.scenario.id !== snapshot.scenario.id || this.snapshot?.scenario.layout_revision !== snapshot.scenario.layout_revision;
    this.snapshot = snapshot;
    this.selection = selection;
    if (changed || !this.network) {
      this.network = geographicNetwork(snapshot.scenario);
      this.roads = [...this.network.edges.values()];
    }
    this.paths = executedPaths(snapshot, this.network);
    this.planned = plannedPaths(snapshot, this.network);
    if (changed || !this.map.getSource('simulation-roads')) {
      const data = { type: 'FeatureCollection', features: [...this.network.edges.values()].map(edge => ({ type: 'Feature', properties: { id: edge.id }, geometry: { type: 'LineString', coordinates: edge.path } })) };
      if (this.map.getSource('simulation-roads')) this.map.getSource('simulation-roads').setData(data);
      else {
        this.map.addSource('simulation-roads', { type: 'geojson', data });
        this.map.addLayer({ id: 'simulation-roads-hit', type: 'line', source: 'simulation-roads', paint: { 'line-width': 20, 'line-opacity': 0 } });
      }
    }
    this.updateMarkers(minute);
    this.draw(minute);
    if (changed) this.fit();
  }

  draw(minute) {
    if (!this.overlay || !this.snapshot || this.failed) return;
    this.minute = minute;
    const { PathLayer, TripsLayer, ScatterplotLayer } = globalThis.deck;
    const s = this.snapshot, closed = new Set(s.closed), selection = this.selection;
    const selectedVan = ['vehicle', 'executed'].includes(selection?.type) ? selection.id : null;
    const browsingRoads = selection?.type === 'roads';
    const selectedEdges = new Set(selection?.type === 'street' ? selection.edgeIds : selection?.type === 'road' ? [selection.id] : []);
    const color = (d, alpha) => [...rgb(colorFor(s, d.truck_id)), selectedVan && selectedVan !== d.truck_id ? 35 : alpha];
    const roads = this.roads;
    const planned = this.draft ? this.draftPreview?.planned ?? [] : this.planned;
    const accessEdges = new Set((this.draft ?? []).map(p => p.access?.edge_id).filter(Boolean));
    const access = (this.draft ?? s.scenario.stations).filter(p => p.access).map(p => ({
      id: p.id, coordinate: p.access.coordinate,
      path: [p.access.coordinate, ...(p.access.facade ? [p.access.facade] : []), [p.longitude, p.latitude]],
    }));
    const [west, south, east, north] = s.scenario.geography.bounds;
    this.overlay.setProps({ layers: [
      new PathLayer({ id: 'roads', data: roads, getPath: d => d.path, getWidth: browsingRoads ? 3 : 2, widthUnits: 'pixels',
        getColor: browsingRoads ? [150, 203, 222, 175] : [180, 193, 205, 58], parameters: { depthCompare: 'always' } }),
      new PathLayer({ id: 'draft-access-roads', data: this.draft ? roads.filter(e => accessEdges.has(e.id) || accessEdges.has(e.source_edge_id)) : [],
        getPath: d => d.path, getColor: [177, 201, 222, 150], getWidth: 3, widthUnits: 'pixels', capRounded: true, parameters: { depthCompare: 'always' } }),
      new PathLayer({ id: 'planned', data: planned, getPath: d => d.path, getColor: d => color(d, this.draft ? 230 : selectedVan ? 190 : 180),
        getDashArray: [4, 3], extensions: [this.dashes], getWidth: 2.5, widthUnits: 'pixels', capRounded: true, jointRounded: true,
        updateTriggers: { getColor: selectedVan }, parameters: { depthCompare: 'always' } }),
      new PathLayer({ id: 'conditions', data: this.draft ? [] : roads.filter(d => closed.has(d.id) || s.traffic?.[d.id] !== undefined && s.traffic[d.id] !== 1),
        getPath: d => d.path, getColor: d => closed.has(d.id) ? [245, 103, 105] : [255, 190, 90], widthMinPixels: 5, getWidth: 3,
        parameters: { depthCompare: 'always' } }),
      new TripsLayer({ id: 'executed', data: this.draft ? [] : this.paths, getPath: d => d.path, getTimestamps: d => d.timestamps,
        getColor: d => color(d, 245), widthMinPixels: 4, opacity: .95, trailLength: 2, currentTime: minute, capRounded: true,
        updateTriggers: { getColor: selectedVan }, jointRounded: true, shadowEnabled: false, parameters: { depthCompare: 'always' } }),
      new PathLayer({ id: 'selected', data: roads.filter(d => selectedEdges.has(d.id)),
        getPath: d => d.path, getColor: [255, 255, 255], widthMinPixels: 2, getWidth: 1, parameters: { depthCompare: 'always' } }),
      new PathLayer({ id: 'access-connections', data: access, getPath: d => d.path, getWidth: 1.5, widthUnits: 'pixels',
        getColor: [224, 232, 240, 180], getDashArray: [1, 3], extensions: [this.dashes], parameters: { depthCompare: 'always' } }),
      new ScatterplotLayer({ id: 'road-side-stops', data: access, getPosition: d => d.coordinate, getRadius: 4, radiusUnits: 'pixels',
        getFillColor: [22, 28, 33], stroked: true, getLineColor: [224, 232, 240], lineWidthMinPixels: 1.5, parameters: { depthCompare: 'always' } }),
      new PathLayer({ id: 'editing-bounds', data: this.draft ? [[[west, south], [east, south], [east, north], [west, north], [west, south]]] : [],
        getPath: d => d, getColor: [185, 204, 222, 130], getWidth: 1, widthUnits: 'pixels', getDashArray: [5, 5], extensions: [this.dashes] }),
    ] });
    this.positionVehicles(minute);
    document.querySelector('#map-host').dataset.minute = String(minute);
  }

  positionVehicles(minute) {
    if (!this.snapshot || !Number.isFinite(minute)) return;
    for (const vehicle of this.snapshot.vehicles) {
      const marker = this.markers.get(`vehicle:${vehicle.id}`);
      const point = vehicleCoordinate(this.snapshot, vehicle.id, minute, this.network, this.paths);
      if (!marker || !point) continue;
      marker.setLngLat(point);
      const previous = vehicleCoordinate(this.snapshot, vehicle.id, Math.max(0, minute - .001), this.network, this.paths);
      let a = this.map.project(previous), b = this.map.project(point);
      if (Math.hypot(b.x - a.x, b.y - a.y) < 1e-5) {
        const last = this.paths.filter(p => p.truck_id === vehicle.id && p.start <= minute).at(-1);
        const path = last?.path ?? this.planned.find(p => p.truck_id === vehicle.id)?.path;
        if (path?.length > 1) {
          a = this.map.project(last ? path.at(-2) : path[0]);
          b = this.map.project(last ? path.at(-1) : path[1]);
        }
      }
      const element = marker.getElement(), direction = element.querySelector('.vehicle-heading');
      const moving = Math.hypot(b.x - a.x, b.y - a.y) > 1e-5;
      if (moving) element.dataset.heading = String(Math.atan2(b.y - a.y, b.x - a.x) * 180 / Math.PI);
      direction.style.transform = `rotate(${element.dataset.heading ?? 0}deg)`;
    }
  }

  focus(selection) {
    this.selection = selection;
    this.updateMarkers(this.minute);
    this.draw(this.minute);
  }

  updateMarkers(minute) {
    const s = this.snapshot, states = inventoryStates(s), active = new Set();
    const selectedVan = ['vehicle', 'executed'].includes(this.selection?.type) ? this.selection.id : null;
    const stops = s.routes.find(route => route.truck_id === selectedVan)?.stops ?? [];
    const marker = (type, id, coordinate, name, html, className, color, stop) => {
      const key = `${type}:${id}`;
      active.add(key);
      if (!this.markers.has(key)) {
        const element = document.createElement('button');
        element.type = 'button'; element.dataset.id = id;
        element.addEventListener('click', event => { event.stopPropagation(); this.select({ type, id }); });
        this.markers.set(key, new Marker({ element, anchor: 'center' }).setLngLat(coordinate).addTo(this.map));
      }
      const item = this.markers.get(key), element = item.getElement();
      // MapLibre owns its positioning/anchor classes; replace only our visual states.
      element.classList.remove('balanced', 'deficit', 'surplus', 'inaccessible', 'unresolved', 'selected', 'route-stop', 'unrelated');
      element.classList.add(...className.split(' '));
      element.classList.toggle('selected', type === 'vehicle' ? selectedVan === id : this.selection?.id === id && this.selection?.type === type);
      element.classList.toggle('route-stop', stop > 0);
      element.classList.toggle('unrelated', Boolean(selectedVan && (type === 'vehicle' ? id !== selectedVan : !stop)));
      if (stop) element.dataset.stop = String(stop); else delete element.dataset.stop;
      element.setAttribute('aria-label', name); element.title = name;
      element.innerHTML = html;
      if (color) element.style.setProperty('--fleet-color', color);
      item.setLngLat(coordinate);
    };
    for (const station of s.scenario.stations) {
      const state = states.get(station.id);
      const stop = stops.findIndex(item => item.station_id === station.id) + 1;
      marker('station', station.id, Number.isFinite(station.longitude) ? [station.longitude, station.latitude] : this.network.nodes.get(station.node_id),
        `Station ${station.name}, ${state.label}, ${s.inventory[station.id]} scooters, target ${station.target}${stop ? `, stop ${stop}` : ''}`,
        scooterSymbol(s.inventory[station.id]),
        `station-marker ${state.kind}`, selectedVan ? colorFor(s, selectedVan) : null, stop);
    }
    s.vehicles.forEach((v, index) => marker('vehicle', v.id, vehicleCoordinate(s, v.id, minute, this.network, this.paths),
      `Vehicle ${v.id}, ${v.load} scooters onboard`, truckSymbol(index + 1), 'truck-marker', colorFor(s, v.id)));
    for (const [key, item] of this.markers) if (!active.has(key)) { item.remove(); this.markers.delete(key); }
  }

  setDraft(points, selected) {
    this.draft = points;
    if (!points) this.draftPreview = null;
    const active = new Set();
    for (const [index, point] of (points ?? []).entries()) {
      active.add(point.id);
      if (!this.draftMarkers.has(point.id)) {
        const element = document.createElement('button');
        element.type = 'button'; element.className = 'station-marker draft-marker'; element.dataset.id = point.id;
        element.addEventListener('click', event => { event.stopPropagation(); this.onDraftSelect?.(point.id); });
        this.draftMarkers.set(point.id, new Marker({ element }).setLngLat([point.longitude, point.latitude]).addTo(this.map));
      }
      const marker = this.draftMarkers.get(point.id), element = marker.getElement();
      element.classList.toggle('deficit', point.target > point.available);
      element.classList.toggle('balanced', point.target === point.available);
      element.classList.toggle('selected', point.id === selected);
      element.innerHTML = scooterSymbol(point.available);
      element.setAttribute('aria-label', `Edit point ${index + 1}, ${point.available ?? 'unset'} now, ${point.target ?? 'unset'} wanted`);
    }
    for (const [id, marker] of this.draftMarkers) if (!active.has(id)) { marker.remove(); this.draftMarkers.delete(id); }
    this.map.getCanvas().style.cursor = points ? 'crosshair' : '';
    this.draw(this.minute);
  }

  setDraftPreview(snapshot) {
    this.draftPreview = snapshot ? { snapshot, planned: plannedPaths(snapshot, geographicNetwork(snapshot.scenario)) } : null;
    this.draw(this.minute);
  }

  animate(from, duration) {
    if (!this.snapshot || from >= this.snapshot.minute || matchMedia('(prefers-reduced-motion: reduce)').matches) return Promise.resolve();
    const to = this.snapshot.minute;
    return new Promise(resolve => {
      this.resolveAnimation = resolve;
      const start = performance.now();
      const frame = now => {
        const progress = Math.max(0, Math.min(1, (now - start) / duration));
        this.draw(from + (to - from) * progress);
        if (progress < 1) this.frame = requestAnimationFrame(frame);
        else { this.frame = null; this.resolveAnimation = null; resolve(); }
      };
      this.frame = requestAnimationFrame(frame);
    });
  }

  finish() {
    if (this.frame !== null) cancelAnimationFrame(this.frame);
    this.frame = null;
    this.resolveAnimation?.(); this.resolveAnimation = null;
    if (this.snapshot) this.draw(this.snapshot.minute);
  }

  fitStreet(ids) {
    if (!this.network) return;
    const points = ids.flatMap(id => this.network.edges.get(id)?.path ?? []);
    if (!points.length) return;
    const xs = points.map(p => p[0]), ys = points.map(p => p[1]);
    const mobile = innerWidth <= 700;
    this.map.fitBounds([[Math.min(...xs), Math.min(...ys)], [Math.max(...xs), Math.max(...ys)]], {
      padding: mobile ? { left: 36, right: 50, top: 100, bottom: Math.min(350, innerHeight * .42) }
        : { left: 90, right: Math.min(470, innerWidth * .4), top: 70, bottom: 110 },
      maxZoom: 17.5, duration: 0,
    });
  }

  fit() {
    const bounds = this.snapshot?.scenario.geography?.bounds;
    if (!bounds) return;
    this.map.fitBounds([[bounds[0], bounds[1]], [bounds[2], bounds[3]]], {
      padding: { left: innerWidth > 700 ? 320 : 40, right: innerWidth > 700 ? 80 : 72, top: innerWidth > 700 ? 64 : 184, bottom: innerWidth > 700 ? 120 : 236 },
      maxZoom: 16.3, duration: 0,
    });
  }

  destroy() { this.finish(); this.overlay?.finalize(); this.markers.forEach(marker => marker.remove()); this.draftMarkers.forEach(marker => marker.remove()); this.map.remove(); }
}
