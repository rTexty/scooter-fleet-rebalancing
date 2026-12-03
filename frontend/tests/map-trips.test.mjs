import assert from 'node:assert/strict';
import { afterEach, test } from 'node:test';
import { createTripsOverlay } from '../examples/taxi/trips.js';

const originals = Object.fromEntries(['deck', 'requestAnimationFrame', 'cancelAnimationFrame'].map(key => [key, globalThis[key]]));
afterEach(() => {
  for (const [key, value] of Object.entries(originals)) {
    if (value === undefined) delete globalThis[key];
    else globalThis[key] = value;
  }
});

function renderer() {
  let next = 0, now = 0;
  const pending = new Map(), layers = [], overlays = [];
  globalThis.requestAnimationFrame = callback => { pending.set(++next, callback); return next; };
  globalThis.cancelAnimationFrame = id => pending.delete(id);
  globalThis.deck = {
    TripsLayer: class { constructor(props) { this.props = props; layers.push(props); } },
    PolygonLayer: class { constructor(props) { this.props = props; } },
    AmbientLight: class {}, PointLight: class {}, LightingEffect: class {},
    MapLibreOverlay: class {
      constructor(props) { this.props = props; overlays.push(this); }
      setProps(props) { this.layers = props.layers; }
      finalize() { this.finalized = true; }
    },
  };
  return { pending, layers, overlays, tick(milliseconds = 60) {
    now += milliseconds;
    const callbacks = [...pending.values()];
    pending.clear();
    callbacks.forEach(callback => callback(now));
  } };
}

test('preserves the official TripsLayer styling and data accessors', () => {
  const harness = renderer();
  const map = { addControl(control) { this.overlay = control; } };
  const buildings = [{ polygon: [[-74, 40.72], [-74.01, 40.72], [-74.01, 40.73]], height: 36 }];
  const trip = { vendor: 1, path: [[-74, 40.72], [-74.01, 40.73]], timestamps: [0, 10] };
  const playback = createTripsOverlay(map, [trip], buildings, () => assert.fail('unexpected renderer error'));
  const layer = harness.layers.at(-1);
  assert.equal(map.overlay, harness.overlays[0]);
  assert.equal(map.overlay.props.interleaved, true);
  const buildingLayer = map.overlay.layers.find(layer => layer.props.id === 'buildings').props;
  assert.equal(buildingLayer.getElevation(buildings[0]), 36);
  assert.equal(buildingLayer.getPolygon(buildings[0]), buildings[0].polygon);
  assert.equal(layer.data[0], trip);
  assert.equal(layer.getPath(trip), trip.path);
  assert.equal(layer.getTimestamps(trip), trip.timestamps);
  assert.deepEqual(layer.getColor(trip), [23, 184, 190]);
  assert.deepEqual(layer.getColor({ vendor: 0 }), [253, 128, 93]);
  assert.equal(layer.widthMinPixels, 2);
  assert.equal(layer.trailLength, 180);
  assert.equal(layer.opacity, 0.3);
  playback.destroy();
});

test('pause, resume and cleanup keep one animation loop without rebuilding the map', () => {
  const harness = renderer();
  const playback = createTripsOverlay({ addControl() {} }, [], [], () => assert.fail('unexpected error'));
  assert.equal(harness.pending.size, 0);
  playback.setPlaying(true);
  playback.setPlaying(true);
  assert.equal(harness.pending.size, 1);
  harness.tick();
  harness.tick();
  assert.equal(harness.layers.at(-1).currentTime, 601);
  playback.setPlaying(false);
  assert.equal(harness.pending.size, 0);
  harness.tick();
  assert.equal(harness.layers.at(-1).currentTime, 601);
  playback.setPlaying(true);
  harness.tick();
  harness.tick();
  assert.equal(harness.layers.at(-1).currentTime, 602);
  assert.equal(harness.overlays.length, 1);
  playback.destroy();
  assert.equal(harness.pending.size, 0);
  assert.equal(harness.overlays[0].finalized, true);
  playback.setPlaying(true);
  assert.equal(harness.pending.size, 0);
});

test('loops at the upstream duration and supplies fresh layers after context restoration', () => {
  const harness = renderer();
  const playback = createTripsOverlay({ addControl() {} }, [], [], () => assert.fail('unexpected error'));
  playback.setPlaying(true);
  harness.tick();
  harness.tick(72000);
  assert.equal(harness.layers.at(-1).currentTime, 0);
  playback.setPlaying(false);
  const count = harness.layers.length;
  harness.overlays[0].props.onLoad();
  assert.equal(harness.layers.length, count + 1);
  playback.destroy();
});

test('playback uses elapsed time on slow frames and does not jump after a pause', () => {
  const harness = renderer();
  const playback = createTripsOverlay({ addControl() {} }, [], [], () => assert.fail('unexpected error'));
  playback.setPlaying(true);
  harness.tick();
  harness.tick(600);
  assert.equal(harness.layers.at(-1).currentTime, 610);
  playback.setPlaying(false);
  harness.tick(30000);
  playback.setPlaying(true);
  harness.tick();
  assert.equal(harness.layers.at(-1).currentTime, 610);
  playback.destroy();
});

test('renderer failures stop playback and reach the visible error handler', () => {
  const harness = renderer(), failures = [];
  const playback = createTripsOverlay({ addControl() {} }, [], [], error => failures.push(error));
  harness.overlays[0].setProps = () => { throw new Error('WebGL lost'); };
  playback.setPlaying(true);
  harness.tick();
  assert.equal(failures[0].message, 'WebGL lost');
  assert.equal(playback.playing, false);
  assert.equal(harness.pending.size, 0);
  playback.destroy();
});
