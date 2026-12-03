import { Map as GLMap, NavigationControl } from '../../vendor/maplibre/maplibre-gl.mjs';
import { createTripsOverlay } from './trips.js';

const $ = selector => document.querySelector(selector);
let map, playback, failed = false, loadingTimeout;
let wantedPlayback = !matchMedia('(prefers-reduced-motion: reduce)').matches;

function fail(message) {
  failed = true;
  clearTimeout(loadingTimeout);
  playback?.setPlaying(false);
  $('#playback').disabled = true;
  $('#status-text').textContent = message;
  $('#status').hidden = false;
  $('#retry').hidden = false;
  $('#map-host').dataset.ready = 'false';
}

function syncPlayback() {
  if (!playback || failed) return;
  playback.setPlaying(wantedPlayback && !document.hidden);
  $('#playback').textContent = playback.playing ? 'Pause routes' : 'Resume routes';
}

async function loadData(file) {
  const response = await fetch(new URL(file, import.meta.url), { signal: AbortSignal.timeout(20000) });
  if (!response.ok) throw new Error('Sample data unavailable');
  return response.json();
}

async function initialize() {
  let trips, buildings;
  try { [trips, buildings] = await Promise.all([loadData('./trips-v7.json'), loadData('./buildings.json')]); }
  catch { fail('The sample routes or buildings could not load. Reload the local page to try again.'); return; }
  try {
    map = new GLMap({
      container: 'map-host',
      style: 'https://tiles.openfreemap.org/styles/dark',
      center: [-74.005, 40.715], zoom: 14.3, pitch: 45, bearing: 0,
      antialias: true, renderWorldCopies: false,
    });
  } catch { fail('Map graphics are unavailable. Enable browser graphics acceleration or use a WebGL-capable browser.'); return; }
  map.addControl(new NavigationControl({ visualizePitch: true }), 'top-right');
  map.on('error', () => fail('The map could not load completely. Check your internet connection and reload.'));
  map.on('webglcontextlost', () => fail('Map graphics were interrupted. Reload to reconnect the renderer.'));
  loadingTimeout = setTimeout(() => fail('The map is taking too long to load. Check your connection and reload.'), 30000);
  map.once('load', () => {
    clearTimeout(loadingTimeout);
    if (failed) return;
    try {
      playback = createTripsOverlay(map, trips, buildings, () => fail('The route renderer stopped. Reload the page to try again.'));
      if (failed) { playback.destroy(); return; }
      $('#dataset-detail').textContent = `${trips.length.toLocaleString('en')} trips · ${buildings.length.toLocaleString('en')} buildings`;
      $('#playback').disabled = false;
      $('#status').hidden = true;
      $('#map-host').dataset.ready = 'true';
      syncPlayback();
    } catch { fail('The route renderer could not start. Reload the page or check WebGL support.'); }
  });
}

$('#playback').addEventListener('click', () => { wantedPlayback = !playback.playing; syncPlayback(); });
$('#retry').addEventListener('click', () => location.reload());
document.addEventListener('visibilitychange', syncPlayback);
window.addEventListener('pagehide', event => {
  playback?.setPlaying(false);
  if (!event.persisted) { clearTimeout(loadingTimeout); playback?.destroy(); map?.remove(); }
});
window.addEventListener('pageshow', syncPlayback);
initialize();
