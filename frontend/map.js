import { createGeometry, vehiclePosition, movementFrames, positionAt, pathFor } from './geometry.js';
import { escapeHTML as esc, colorFor, number, signed, stationName, inventoryStates } from './format.js';

const shortName = value => String(value).length > 15 ? `${String(value).slice(0, 14)}…` : value;

export class NetworkMap {
  constructor(svg, onSelect) {
    this.svg = svg;
    this.zoom = 1;
    this.pan = { x: 0, y: 0 };
    this.bounds = { width: 1000, height: 700 };
    this.animation = null;
    svg.addEventListener('click', event => {
      const target = event.target.closest('[data-kind]');
      if (target) onSelect({ type: target.dataset.kind, id: target.dataset.id });
    });
    svg.addEventListener('keydown', event => {
      const target = event.target.closest('[data-kind]');
      if (target && ['Enter', ' '].includes(event.key)) { event.preventDefault(); onSelect({ type: target.dataset.kind, id: target.dataset.id }); }
      if (event.target === svg && ['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'].includes(event.key)) {
        event.preventDefault();
        this.pan = { x: this.pan.x + (event.key === 'ArrowLeft' ? -30 : event.key === 'ArrowRight' ? 30 : 0), y: this.pan.y + (event.key === 'ArrowUp' ? -30 : event.key === 'ArrowDown' ? 30 : 0) };
        this.viewport();
      }
    });
    svg.addEventListener('pointerdown', event => {
      if (event.button !== 0 || event.target.closest('[data-kind]')) return;
      this.drag = { x: event.clientX, y: event.clientY, pan: { ...this.pan } };
      svg.setPointerCapture(event.pointerId);
    });
    svg.addEventListener('pointermove', event => {
      if (!this.drag) return;
      const scale = Math.min(svg.clientWidth / this.bounds.width, svg.clientHeight / this.bounds.height) * this.zoom;
      this.pan = { x: this.drag.pan.x - (event.clientX - this.drag.x) / scale, y: this.drag.pan.y - (event.clientY - this.drag.y) / scale };
      this.viewport();
    });
    svg.addEventListener('pointerup', () => { this.drag = null; });
    svg.addEventListener('pointercancel', () => { this.drag = null; });
    new ResizeObserver(() => this.viewport()).observe(svg);
  }

  viewport(multiplier) {
    if (multiplier) this.zoom = Math.max(0.7, Math.min(5, this.zoom * multiplier));
    const width = this.bounds.width / this.zoom, height = this.bounds.height / this.zoom;
    this.pan = { x: Math.max(-500, Math.min(500, this.pan.x)), y: Math.max(-350, Math.min(350, this.pan.y)) };
    this.svg.setAttribute('viewBox', `${500 - width / 2 + this.pan.x} ${350 - height / 2 + this.pan.y} ${width} ${height}`);
    const screenScale = Math.min(this.svg.clientWidth / width, this.svg.clientHeight / height);
    if (screenScale > 0) {
      this.svg.style.setProperty('--map-label-size', `${11 / screenScale}px`);
      this.svg.style.setProperty('--map-symbol-size', `${14 / screenScale}px`);
      for (const circle of this.svg.querySelectorAll('.station-ring')) circle.setAttribute('r', 9 / screenScale);
      for (const circle of this.svg.querySelectorAll('.truck-circle')) circle.setAttribute('r', 13 / screenScale);
      for (const label of this.svg.querySelectorAll('.station-label')) label.setAttribute('y', 25 / screenScale);
      for (const label of this.svg.querySelectorAll('.station-symbol,.truck-number')) label.setAttribute('y', 4 / screenScale);
      const occupied = [];
      const labels = [...this.svg.querySelectorAll('.station-label')].sort((a, b) => Number(b.parentElement.classList.contains('selected')) - Number(a.parentElement.classList.contains('selected')));
      for (const label of labels) {
        label.style.visibility = '';
        const box = label.getBoundingClientRect();
        if (!box.width) continue;
        if (occupied.some(other => box.left < other.right + 4 && box.right + 4 > other.left && box.top < other.bottom + 2 && box.bottom + 2 > other.top)) label.style.visibility = 'hidden';
        else occupied.push(box);
      }
    }
    const scale = document.querySelector('#scale');
    scale.hidden = !this.geometry || this.geometry.schematic;
    if (!scale.hidden) {
      const pixelsPerKm = this.geometry.scale * Math.min(this.svg.clientWidth / width, this.svg.clientHeight / height);
      scale.textContent = `${number(60 / pixelsPerKm, 2)} km`;
    }
  }

  fit() { this.zoom = 1; this.pan = { x: 0, y: 0 }; this.viewport(); }

  render(snapshot, selection, expanded = false) {
    this.finishAnimation();
    this.snapshot = snapshot;
    this.geometry = createGeometry(snapshot.scenario);
    const g = this.geometry, focused = selection?.type === 'vehicle' ? selection.id : null;
    const points = [...g.nodes.values()];
    if (points.length) this.bounds = { width: Math.max(200, Math.max(...points.map(p => p.x)) - Math.min(...points.map(p => p.x)) + 100), height: Math.max(200, Math.max(...points.map(p => p.y)) - Math.min(...points.map(p => p.y)) + 100) };
    const roadPairs = new Map();
    for (const edge of g.edges.values()) {
      const key = JSON.stringify([edge.from, edge.to].sort());
      if (!roadPairs.has(key)) roadPairs.set(key, edge);
    }
    const roads = [...roadPairs.values()];
    const allPaths = pathFor(roads.map(edge => edge.id), g);
    const blocks = g.blocks.map(points => {
      const center = { x: points.reduce((sum, p) => sum + p.x, 0) / points.length, y: points.reduce((sum, p) => sum + p.y, 0) / points.length };
      return `<polygon class="city-block" points="${points.map(p => {
        const distance = Math.hypot(center.x - p.x, center.y - p.y), inset = Math.min(14, distance / 4);
        return distance ? `${p.x + (center.x - p.x) * inset / distance},${p.y + (center.y - p.y) * inset / distance}` : `${p.x},${p.y}`;
      }).join(' ')}"/>`;
    }).join('');
    const routes = snapshot.vehicles.map(vehicle => {
      const route = snapshot.routes.find(item => item.truck_id === vehicle.id);
      const ids = [...(vehicle.edge_id ? [vehicle.edge_id] : []), ...(route?.stops ?? []).flatMap(stop => stop.edge_ids)];
      const path = pathFor(ids, g), opacity = focused && vehicle.id !== focused ? 0.22 : 0.85;
      return `<path class="fleet-route" d="${path}" stroke="white" stroke-width="8" opacity="${opacity}"/><path class="fleet-route" d="${path}" stroke="${colorFor(snapshot, vehicle.id)}" stroke-width="4" opacity="${opacity}"/>`;
    }).join('');
    const hits = roads.map(edge => `<path class="road-hit" d="${pathFor([edge.id], g)}" data-kind="road" data-id="${esc(edge.id)}" tabindex="0" role="button" aria-label="Inspect road ${esc(edge.from)} to ${esc(edge.to)}"><title>${esc(edge.id)} · ${number(edge.distance_km, 2)} km</title></path>`).join('');
    const closed = `<path class="road-closed" d="${pathFor(snapshot.closed, g)}"/>`;
    const traffic = `<path class="road-traffic" d="${pathFor(Object.keys(snapshot.traffic ?? {}).filter(id => snapshot.traffic[id] > 1), g)}"/>`;
    const chosen = selection?.type === 'road' ? `<path class="road-selected" d="${pathFor([selection.id], g)}"/>` : '';
    const explored = expanded ? (snapshot.inspector?.expanded ?? []).map(id => {
      const p = g.nodes.get(id);
      return p ? `<circle cx="${p.x}" cy="${p.y}" r="19" fill="#5055d8" opacity=".15"/>` : '';
    }).join('') : '';
    this.svg.innerHTML = `<title>${esc(snapshot.scenario.id)} road network</title><desc>Routes follow scenario edges. Plus means surplus stock; minus means shortage. Dashed red roads are closed.</desc>${blocks}<path class="road-casing" d="${allPaths}"/><path class="road-surface" d="${allPaths}"/><path class="road-center" d="${allPaths}"/>${explored}${traffic}${routes}${chosen}${closed}${hits}${this.stations(snapshot, selection)}<g id="map-vehicles">${this.vehicles(snapshot, selection)}</g>`;
    document.querySelector('#map-empty').hidden = true;
    document.querySelector('#map-description').textContent = g.schematic ? 'Topology only · coordinates unavailable' : `${snapshot.scenario.nodes.length} junctions · ${snapshot.scenario.edges.length} directed roads · coordinates in km`;
    this.viewport();
  }

  stations(snapshot, selection) {
    const inventory = inventoryStates(snapshot);
    for (const kind of ['inaccessible', 'unresolved']) document.querySelector(`#${kind}-legend`).hidden = ![...inventory.values()].some(value => value.kind === kind);
    return snapshot.scenario.stations.map(station => {
      const p = this.geometry.nodes.get(station.node_id);
      if (!p) return '';
      const actual = snapshot.inventory[station.id], { delta, kind, label } = inventory.get(station.id);
      const [fill, ink, symbol] = { surplus: ['#deebfb', '#3766a5', '+'], deficit: ['#f5d69c', '#79500c', '−'], balanced: ['#d8e9df', '#287454', '·'], inaccessible: ['#a93636', '#fff', '×'], unresolved: ['#fbe1dc', '#a93636', '!'] }[kind];
      return `<g class="station-marker ${kind} ${selection?.type === 'station' && selection.id === station.id ? 'selected' : ''}" transform="translate(${p.x},${p.y})" data-kind="station" data-id="${esc(station.id)}" role="button" tabindex="0" aria-label="Station ${esc(stationName(snapshot, station.id))}, ${label}, ${number(actual)} scooters, target ${number(station.target)}"><title>${esc(stationName(snapshot, station.id))} (${esc(station.id)}) · ${label} · stock ${number(actual)} / target ${number(station.target)}</title><circle class="station-ring" r="13" fill="${fill}"/><text class="station-symbol" y="5" fill="${ink}">${symbol}</text><text class="station-label" y="30">${esc(shortName(stationName(snapshot, station.id)))} · ${signed(delta)}</text></g>`;
    }).join('');
  }

  vehicles(snapshot, selection) {
    return snapshot.vehicles.map(vehicle => {
      const p = vehiclePosition(vehicle, this.geometry);
      if (!p) return '';
      const index = snapshot.scenario.trucks.findIndex(truck => truck.id === vehicle.id);
      return `<g class="truck-marker ${selection?.type === 'vehicle' && selection.id === vehicle.id ? 'selected' : ''}" data-kind="vehicle" data-id="${esc(vehicle.id)}" transform="translate(${p.x},${p.y})" role="button" tabindex="0" aria-label="Vehicle ${esc(vehicle.id)}, load ${number(vehicle.load)}"><title>${esc(vehicle.id)} · ${number(vehicle.load)} scooters onboard</title><circle class="truck-circle" r="15" fill="${colorFor(snapshot, vehicle.id)}"/><text class="truck-number" y="4.5">${index + 1}</text></g>`;
    }).join('');
  }

  animate(before, after, duration) {
    if (matchMedia('(prefers-reduced-motion: reduce)').matches || !before || duration <= 0) return Promise.resolve();
    const markers = [...this.svg.querySelectorAll('.truck-marker')].map(element => ({ element, frames: movementFrames(before, after, element.dataset.id, this.geometry) }));
    return new Promise(resolve => {
      const start = performance.now();
      const update = progress => {
        for (const marker of markers) {
          const point = positionAt(marker.frames, progress);
          if (point) marker.element.setAttribute('transform', `translate(${point.x},${point.y})`);
        }
      };
      const tick = time => {
        const progress = Math.min(1, (time - start) / duration);
        update(progress);
        if (progress < 1) this.animation.frame = requestAnimationFrame(tick);
        else { this.animation = null; resolve(); }
      };
      this.animation = { frame: requestAnimationFrame(tick), finish: () => { update(1); resolve(); } };
      update(0);
    });
  }

  finishAnimation() {
    if (!this.animation) return;
    cancelAnimationFrame(this.animation.frame);
    this.animation.finish();
    this.animation = null;
  }
}
