/**
 * @license
 * Copyright 2026 Google LLC.
 * SPDX-License-Identifier: Apache-2.0 AND MIT
 *
 * Adapted from googlemaps-samples/js-api-samples, commit
 * 14102138f1ab432453761d3bd9cc371e58ae64d5, deckgl-tripslayer.
 * Layer settings and lighting adapted from the MIT-licensed vis.gl TripsLayer
 * example at 0b3c1abee870bd295fd2e4a5f775761ef49376a6.
 * Switchyard changes: local assets, MapLibreOverlay, pause and cleanup,
 * renderer error reporting and WebGL context restoration.
 */

const LOOP_LENGTH = 1800;
const VENDOR_COLORS = [[253, 128, 93], [23, 184, 190]];

export function createTripsOverlay(map, data, buildings, onError) {
  const { MapLibreOverlay, TripsLayer, PolygonLayer, AmbientLight, PointLight, LightingEffect } = globalThis.deck;
  // Open at 21:10 in the original sample, where several recorded trips are active.
  let currentTime = 600, lastFrame = null, frame = null, playing = false, destroyed = false;
  let overlay;
  const props = {
    id: 'trips', data,
    getPath: d => d.path,
    getTimestamps: d => d.timestamps,
    getColor: d => VENDOR_COLORS[d.vendor],
    opacity: 0.3,
    widthMinPixels: 2,
    rounded: true,
    trailLength: 180,
    shadowEnabled: false,
  };
  const buildingProps = {
    id: 'buildings', data: buildings, extruded: true, wireframe: false, opacity: 0.5,
    getPolygon: building => building.polygon,
    getElevation: building => building.height,
    getFillColor: [74, 80, 87],
    material: { ambient: 0.1, diffuse: 0.6, shininess: 32, specularColor: [60, 64, 70] },
  };

  function draw() {
    if (destroyed) return;
    try { overlay?.setProps({ layers: [new TripsLayer({ ...props, currentTime }), new PolygonLayer(buildingProps)] }); }
    catch (error) { setPlaying(false); onError(error); }
  }

  function animate(timestamp) {
    frame = null;
    if (!playing || destroyed) return;
    // Match the upstream 108-second loop without tying playback speed to GPU FPS.
    if (lastFrame !== null) currentTime = (currentTime + (timestamp - lastFrame) / 60) % LOOP_LENGTH;
    lastFrame = timestamp;
    draw();
    if (playing) frame = requestAnimationFrame(animate);
  }

  function setPlaying(value) {
    playing = Boolean(value) && !destroyed;
    if (playing && frame === null) frame = requestAnimationFrame(animate);
    else if (!playing) {
      lastFrame = null;
      if (frame !== null) { cancelAnimationFrame(frame); frame = null; }
    }
  }

  overlay = new MapLibreOverlay({
    interleaved: true,
    effects: [new LightingEffect({
      ambientLight: new AmbientLight({ color: [255, 255, 255], intensity: 1 }),
      pointLight: new PointLight({ color: [255, 255, 255], intensity: 2, position: [-74.05, 40.7, 8000] }),
    })],
    onLoad: draw, onError: error => { setPlaying(false); onError(error); },
  });
  draw();
  map.addControl(overlay);
  return {
    get playing() { return playing; },
    setPlaying,
    destroy() {
      if (destroyed) return;
      setPlaying(false);
      destroyed = true;
      overlay.finalize();
    },
  };
}
