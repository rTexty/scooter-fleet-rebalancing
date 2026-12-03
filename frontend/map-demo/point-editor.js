import { request, validateSnapshot } from '../api.js';
import { escapeHTML as esc } from '../format.js';

const $ = selector => document.querySelector(selector);
export class PointEditor {
  constructor({ map, algorithm, pause, apply, closePanels, changed }) {
    Object.assign(this, { map, algorithm, pause, apply, closePanels, changed, points: [], sequence: 0, active: false, pending: false });
    $('#cancel-points').onclick = () => this.close();
    $('#place-point').onclick = () => this.setPlacing(!this.placing);
    $('#map-host').addEventListener('keydown', event => {
      if (this.placing && event.key === 'Enter' && event.target === this.map().map.getCanvas()) {
        event.preventDefault();
        this.add(this.map().map.getCenter().toArray());
      }
    });
    $('#clear-points').onclick = () => { this.sequence++; this.pending = false; this.points = []; this.selected = null; this.render(); };
    $('#point-select').onchange = e => this.select(e.target.value);
    $('#remove-point').onclick = () => { this.points = this.points.filter(p => p.id !== this.selected); this.selected = null; this.render(); };
    $('#point-form').onsubmit = e => e.preventDefault();
    for (const [id, key] of [['point-available', 'available'], ['point-target', 'target']]) {
      $(`#${id}`).oninput = e => {
        this.points = this.points.map(p => p.id === this.selected ? { ...p, [key]: e.target.value === '' ? null : Number(e.target.value) } : p);
        this.summary(); this.updateMap(); this.queuePreview();
      };
    }
    $('#point-form').addEventListener('click', event => {
      const button = event.target.closest('[data-adjust]');
      if (!button || this.saving) return;
      const input = $(`#point-${button.dataset.adjust}`);
      const value = Number.isInteger(input.valueAsNumber) ? input.valueAsNumber : 0;
      input.value = Math.max(0, Math.min(1000, value + Number(button.dataset.delta)));
      input.dispatchEvent(new Event('input', { bubbles: true }));
    });
    $('#apply-points').onclick = () => this.submit();
  }

  open(snapshot, selected = null) {
    this.pause(); this.closePanels(); this.active = true; this.source = snapshot.scenario;
    this.points = this.source.stations.map(s => {
      const node = this.source.nodes.find(n => n.id === s.node_id);
      return { id: s.id, longitude: s.longitude ?? node.longitude, latitude: s.latitude ?? node.latitude, available: s.available, target: s.target, access: s.access };
    });
    this.selected = null; this.pending = false;
    $('#points-panel').hidden = false;
    $('#edit-points').setAttribute('aria-expanded', 'true');
    this.map().onPlace = coordinate => this.add(coordinate);
    this.map().onDraftSelect = id => this.select(id, false);
    document.body.classList.add('map-editing');
    this.render();
    this.changed();
    if (selected) { this.select(selected); $('#point-available').focus(); }
    else $('#point-select').focus();
  }

  close() {
    this.setPlacing(false);
    this.active = false;
    clearTimeout(this.previewTimer); this.previewSequence = (this.previewSequence ?? 0) + 1; this.previewKey = null;
    $('#points-panel').hidden = true;
    $('#edit-points').setAttribute('aria-expanded', 'false');
    this.map().onPlace = null; this.map().onDraftSelect = null;
    this.map().setDraft(null);
    document.body.classList.remove('map-editing');
    this.changed();
    $('#edit-points').focus();
  }

  setPlacing(enabled) {
    this.placing = enabled;
    document.body.classList.toggle('placing-point', enabled);
    $('#place-point').setAttribute('aria-pressed', String(enabled));
    $('#place-point').textContent = enabled ? 'Cancel placement' : 'Add on map';
    this.sequence++; this.pending = false;
    if (enabled) {
      $('#point-status').textContent = document.documentElement.dataset.input === 'keyboard'
        ? 'Pan with arrow keys. Press Enter to place at the crosshair.'
        : 'Tap the map where you want the scooters.';
      this.map().map.getCanvas().focus({ preventScroll: true });
    } else {
      $('#point-status').textContent = '';
      this.summary();
    }
  }

  async add(coordinate) {
    if (!this.active || this.saving || this.pending) return;
    if (this.points.length >= 50) { $('#point-status').textContent = 'Up to 50 points per layout. Remove a point before adding another.'; return; }
    const sequence = ++this.sequence;
    this.pending = true; this.summary();
    $('#point-status').textContent = 'Finding a road-side approach…';
    try {
      const access = await request('/api/point', { scenario_id: this.source.layout_base ?? this.source.id, coordinate });
      if (!this.active || sequence !== this.sequence) return;
      const id = `point_${crypto.randomUUID().replaceAll('-', '')}`;
      this.points = [...this.points, { id, longitude: coordinate[0], latitude: coordinate[1], available: 0, target: 0, access }];
      this.setPlacing(false);
      this.select(id, false);
      if (document.documentElement.dataset.input === 'keyboard') $('#point-available').focus({ preventScroll: true });
    } catch (error) {
      if (sequence === this.sequence && this.active) $('#point-status').textContent = error.message;
    } finally {
      if (sequence === this.sequence) { this.pending = false; this.summary(); }
    }
  }

  visibleCenter() {
    const panel = $('#points-panel').getBoundingClientRect();
    const overview = $('#dispatch').getBoundingClientRect();
    return innerWidth <= 700 ? [innerWidth / 2, (overview.bottom + panel.top) / 2] : [(overview.right + panel.left) / 2, innerHeight / 2];
  }

  select(id, pan = true) {
    this.selected = id; this.render();
    const point = this.points.find(p => p.id === id);
    if (point && pan) {
      const [x, y] = this.visibleCenter();
      this.map().map.easeTo({ center: [point.longitude, point.latitude], offset: [x - innerWidth / 2, y - innerHeight / 2], duration: 0 });
    }
  }

  render() {
    $('#point-select').innerHTML = '<option value="">Choose a point</option>' + this.points.map((p, i) => `<option value="${esc(p.id)}">Point ${i + 1} · ${p.available ?? '—'} → ${p.target ?? '—'}</option>`).join('');
    $('#point-select').value = this.selected ?? '';
    const point = this.points.find(p => p.id === this.selected);
    $('#point-form').hidden = !point;
    if (point) {
      $('#point-available').value = point.available ?? '';
      $('#point-target').value = point.target ?? '';
      const access = point.access;
      $('#point-access').textContent = access ? `Van stops on ${access.street}. ${access.building_id ? 'Approach via the closest unobstructed building side.' : 'Nearest unobstructed road-side approach.'} ${access.access_m} m from point to stop. The dotted connector is on-site access, not a van route.` : 'Existing road-junction stop.';
    }
    $('#point-status').textContent = point ? '' : 'Select a location to edit or tap the map to add one.';
    this.summary(); this.updateMap(); this.queuePreview();
  }

  summary() {
    const valid = this.points.every(p => [p.available, p.target].every(n => Number.isInteger(n) && n >= 0 && n <= 1000));
    const now = this.points.reduce((n, p) => n + (p.available ?? 0), 0);
    const wanted = this.points.reduce((n, p) => n + (p.target ?? 0), 0);
    const onboard = this.source?.trucks.reduce((n, t) => n + t.initial_load, 0) ?? 0;
    const difference = now + onboard - wanted;
    $('#layout-balance').textContent = !valid ? 'Use whole quantities from 0 to 1000.' : difference === 0 ? `${now + onboard} available · ${wanted} assigned` : difference < 0 ? `Add ${-difference} scooters or lower destination quantities.` : `Assign ${difference} more scooters to destinations.`;
    $('#apply-points').disabled = !valid || difference !== 0 || !this.points.length || this.pending || this.saving;
    const p = this.points.find(p => p.id === this.selected), delta = p ? p.available - p.target : 0;
    $('#point-action').textContent = !p || p.available === null || p.target === null ? '' : delta > 0 ? `Pick up ${delta} scooters` : delta < 0 ? `Deliver ${-delta} scooters` : 'Balanced · no transfer needed';
    if (p) $('#point-select').selectedOptions[0].textContent = `Point ${this.points.indexOf(p) + 1} · ${p.available ?? '—'} → ${p.target ?? '—'}`;
    for (const button of document.querySelectorAll('[data-adjust]')) {
      const value = p?.[button.dataset.adjust] ?? 0;
      button.disabled = this.saving || !p || (Number(button.dataset.delta) < 0 ? value <= 0 : value >= 1000);
    }
  }

  updateMap() {
    this.map().setDraft(this.points, this.selected);
  }

  payload() {
    return { scenario_id: this.source.layout_base ?? this.source.id, algorithm: this.algorithm(), period: this.source.period,
      fleet_size: this.source.trucks.length, points: this.points.map(({ id, longitude, latitude, available, target }) => ({ id, longitude, latitude, available, target })) };
  }

  queuePreview() {
    const body = this.payload(), key = JSON.stringify(body);
    if (key === this.previewKey) return;
    this.previewKey = key;
    clearTimeout(this.previewTimer);
    const sequence = this.previewSequence = (this.previewSequence ?? 0) + 1;
    this.map().setDraftPreview(null);
    if ($('#apply-points').disabled) { $('#route-preview-status').textContent = 'Match pickup and delivery totals to preview routes.'; return; }
    $('#route-preview-status').textContent = 'Calculating truck routes…';
    this.previewTimer = setTimeout(async () => {
      try {
        const preview = validateSnapshot(await request('/api/layout/preview', body));
        if (!this.active || sequence !== this.previewSequence) return;
        this.map().setDraftPreview(preview);
        const stops = preview.routes.reduce((sum, route) => sum + route.stops.length, 0);
        $('#route-preview-status').textContent = stops ? `Route preview · ${stops} stops` : 'No transfers needed.';
      } catch (error) {
        if (this.active && sequence === this.previewSequence) $('#route-preview-status').textContent = `Route preview unavailable: ${error.message}`;
      }
    }, 300);
  }

  async submit() {
    if ($('#apply-points').disabled) return;
    this.saving = true; this.summary();
    for (const element of $('#points-panel').querySelectorAll('button,input,select')) element.disabled = true;
    $('#point-status').textContent = 'Building routes for your points…';
    try {
      await this.apply(this.payload());
      this.close();
    } catch (error) { $('#point-status').textContent = error.message; }
    finally {
      this.saving = false;
      for (const element of $('#points-panel').querySelectorAll('button,input,select')) element.disabled = false;
      this.summary();
      this.changed();
    }
  }
}
