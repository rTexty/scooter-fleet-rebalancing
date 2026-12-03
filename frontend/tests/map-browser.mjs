import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { readFile, mkdir, writeFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { extname, resolve, sep } from 'node:path';

const root = fileURLToPath(new URL('../', import.meta.url));
const evidence = resolve(root, 'tests/evidence');
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright');
const checks = [];
const server = createServer(async (req, res) => {
  const pathname = new URL(req.url, 'http://127.0.0.1').pathname;
  const file = resolve(root, `.${pathname.endsWith('/') ? `${pathname}index.html` : pathname}`);
  if (!file.startsWith(`${root.replace(/\/$/, '')}${sep}`)) { res.writeHead(403).end(); return; }
  try {
    res.setHeader('Content-Type', ({ '.html': 'text/html', '.css': 'text/css', '.js': 'text/javascript', '.mjs': 'text/javascript', '.json': 'application/json', '.svg': 'image/svg+xml' })[extname(file)] ?? 'application/octet-stream');
    res.end(await readFile(file));
  } catch { res.writeHead(404).end(); }
});
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
const origin = `http://127.0.0.1:${server.address().port}`, url = `${origin}/examples/taxi/index.html`;
let browser;
const instrument = async page => {
  // Observe real renderer instances; do not mock maps, tiles, layers, data or requests.
  await page.route('**/examples/taxi/setup.js', async route => route.fulfill({ contentType: 'text/javascript', body: `${await readFile(resolve(root, 'examples/taxi/setup.js'), 'utf8')}\nwindow.inspectMap = () => map;` }));
};
const waitReady = page => page.waitForFunction(() => document.querySelector('#map-host').dataset.ready === 'true', {}, { timeout: 40000 });
const currentTime = page => page.evaluate(() => inspectMap()._controls.find(control => control instanceof deck.MapLibreOverlay)._deck.props.layers.find(layer => layer.id === 'trips').props.currentTime);

try {
  await mkdir(evidence, { recursive: true });
  for (const asset of JSON.parse(await readFile(resolve(root, 'map-demo/provenance.json'), 'utf8'))) {
    const hash = createHash('sha256').update(await readFile(resolve(root, 'map-demo', asset.file))).digest('hex');
    assert.equal(hash, asset.sha256, `${asset.file} matches the upstream download`);
  }
  checks.push('Pinned original datasets, licenses and renderer hashes');
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH, args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  const page = await context.newPage();
  await instrument(page);
  await page.coverage.startJSCoverage({ resetOnNavigation: false });
  const errors = [], externalHosts = new Set(), remoteResponses = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('request', request => { if (!request.url().startsWith(origin) && !request.url().startsWith('blob:')) externalHosts.add(new URL(request.url()).hostname); });
  page.on('response', response => { if (response.url().includes('openfreemap.org')) remoteResponses.push({ url: response.url(), status: response.status() }); });
  await page.goto(url);
  await waitReady(page);
  assert.equal(await page.locator('input').count(), 0, 'no key entry');
  assert.match(await page.locator('#dataset-detail').innerText(), /996 trips · 999 buildings/);
  await page.waitForFunction(() => inspectMap()._controls.some(control => control instanceof deck.MapLibreOverlay && control._deck?.isInitialized));
  const initialTime = await currentTime(page);
  await page.waitForFunction(time => inspectMap()._controls.find(control => control instanceof deck.MapLibreOverlay)._deck.props.layers[0].props.currentTime > time + 3, initialTime);
  await page.getByRole('button', { name: 'Pause routes', exact: true }).click();
  const pausedTime = await currentTime(page);
  await page.waitForTimeout(600);
  assert.equal(await currentTime(page), pausedTime);
  const mapFacts = await page.evaluate(() => {
    const map = inspectMap(), overlay = map._controls.find(control => control instanceof deck.MapLibreOverlay);
    return { pitch: map.getPitch(), zoom: map.getZoom(), features: map.queryRenderedFeatures().length, vectorSource: map.getStyle().sources.openmaptiles.type, sharedCanvas: overlay.getCanvas() === map.getCanvas(), layerIds: overlay._deck.props.layers.map(layer => layer.id), buildings: overlay._deck.props.layers.find(layer => layer.id === 'buildings').props.data.length };
  });
  assert.equal(mapFacts.pitch, 45);
  assert.ok(mapFacts.features > 100, 'actual rendered geographic features');
  assert.equal(mapFacts.vectorSource, 'vector');
  assert.equal(mapFacts.sharedCanvas, true);
  assert.deepEqual(mapFacts.layerIds, ['trips', 'buildings']);
  assert.equal(mapFacts.buildings, 999);
  assert.deepEqual([...externalHosts], ['tiles.openfreemap.org']);
  assert.ok(remoteResponses.some(response => /\.pbf$/.test(response.url) && response.status === 200));
  assert.ok(remoteResponses.every(response => response.status === 200));
  await page.screenshot({ path: resolve(evidence, 'openfreemap-desktop.png') });
  checks.push('Real OpenFreeMap tiles, shared WebGL canvas, 996 animated trips, 999 3D buildings, no key or Google calls');

  await page.getByRole('button', { name: 'Zoom in', exact: true }).click();
  await page.waitForFunction(zoom => inspectMap().getZoom() > zoom + 0.9, mapFacts.zoom);
  await page.evaluate(() => inspectMap().jumpTo({ zoom: 14.3, pitch: 0 }));
  await page.waitForTimeout(600);
  await page.screenshot({ path: resolve(evidence, 'openfreemap-flat.png') });
  await page.evaluate(() => inspectMap().jumpTo({ pitch: 45 }));
  await page.getByRole('button', { name: 'Resume routes', exact: true }).click();
  await page.waitForFunction(time => inspectMap()._controls.find(control => control instanceof deck.MapLibreOverlay)._deck.props.layers[0].props.currentTime > time, pausedTime);
  await page.evaluate(() => { Object.defineProperty(document, 'hidden', { value: true, configurable: true }); document.dispatchEvent(new Event('visibilitychange')); });
  const hiddenTime = await currentTime(page);
  await page.waitForTimeout(300);
  assert.equal(await currentTime(page), hiddenTime);
  await page.evaluate(() => { Object.defineProperty(document, 'hidden', { value: false, configurable: true }); document.dispatchEvent(new Event('visibilitychange')); });
  await page.waitForFunction(time => inspectMap()._controls.find(control => control instanceof deck.MapLibreOverlay)._deck.props.layers[0].props.currentTime > time, hiddenTime);
  checks.push('Real playback pause/resume, hidden-tab pause, native zoom and flat/tilted camera');

  await page.getByRole('button', { name: 'Pause routes', exact: true }).click();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(600);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  assert.equal(await page.locator('.maplibregl-canvas').evaluate(canvas => canvas.getBoundingClientRect().width), 390);
  const toolbarBox = await page.locator('#toolbar').boundingBox();
  const navigationBox = await page.locator('.maplibregl-ctrl-top-right').boundingBox();
  assert.ok(toolbarBox.x + toolbarBox.width < navigationBox.x, 'toolbar does not cover map navigation');
  await page.screenshot({ path: resolve(evidence, 'openfreemap-mobile.png') });
  assert.equal(await page.locator('.maplibregl-ctrl-attrib').isVisible(), true);
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.reload();
  await waitReady(page);
  await page.getByRole('button', { name: 'Resume routes', exact: true }).waitFor();
  assert.equal(await currentTime(page), 600);
  checks.push('Mobile canvas/controls/attribution, no overflow, reduced motion starts paused');

  await page.route('https://tiles.openfreemap.org/styles/dark', route => route.abort('failed'));
  await page.reload();
  await page.getByRole('button', { name: 'Reload map' }).waitFor();
  assert.match(await page.locator('#status').innerText(), /could not load completely/);
  await page.screenshot({ path: resolve(evidence, 'openfreemap-network-error.png') });
  await page.unroute('https://tiles.openfreemap.org/styles/dark');
  await page.getByRole('button', { name: 'Reload map' }).click();
  await waitReady(page);
  await page.route('**/examples/taxi/buildings.json', route => route.fulfill({ status: 503, body: 'Unavailable' }));
  await page.reload();
  await page.getByRole('button', { name: 'Reload map' }).waitFor();
  assert.match(await page.locator('#status').innerText(), /routes or buildings could not load/);
  assert.equal(await page.locator('canvas').count(), 0);
  checks.push('Blocked map service and missing local data surface recovery; reload restores the real map');

  const noGraphics = await context.newPage();
  await noGraphics.addInitScript(() => {
    const original = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function(type, ...args) { return /webgl/.test(type) ? null : original.call(this, type, ...args); };
  });
  await noGraphics.goto(url);
  await noGraphics.getByText('Map graphics are unavailable.', { exact: false }).waitFor();
  await noGraphics.close();
  checks.push('Unsupported WebGL has an explicit recovery state');
  assert.deepEqual(errors, []);
  const sourceCoverage = new Map();
  for (const entry of await page.coverage.stopJSCoverage()) {
    if (!entry.source || !['/examples/taxi/setup.js', '/examples/taxi/trips.js'].includes(new URL(entry.url).pathname)) continue;
    const covered = new Uint8Array(entry.source.length);
    const ranges = entry.functions.flatMap(fn => fn.ranges).sort((a, b) => (b.endOffset - b.startOffset) - (a.endOffset - a.startOffset));
    for (const range of ranges) covered.fill(range.count > 0 ? 1 : 0, range.startOffset, range.endOffset);
    const file = new URL(entry.url).pathname, previous = sourceCoverage.get(file);
    sourceCoverage.set(file, previous ? covered.map((value, index) => value || previous[index]) : covered);
  }
  const coverage = Object.fromEntries([...sourceCoverage].map(([file, bytes]) => [file, Math.round(1000 * bytes.reduce((sum, byte) => sum + byte, 0) / bytes.length) / 10]));
  await writeFile(resolve(evidence, 'openfreemap-browser-report.json'), JSON.stringify({ liveMap: true, mockedRenderer: false, checks, mapFacts, externalHosts: [...externalHosts], successfulMapResponses: remoteResponses.filter(response => response.status === 200).length, errors, sourceCoveragePercent: coverage }, null, 2) + '\n');
  checks.forEach(check => console.log(`PASS ${check}`));
} finally {
  await browser?.close();
  await new Promise(resolve => server.close(resolve));
}
