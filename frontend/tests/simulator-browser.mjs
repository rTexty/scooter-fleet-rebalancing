import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { createInterface } from 'node:readline';
import { readFile, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { resolve } from 'node:path';

const frontend = fileURLToPath(new URL('../', import.meta.url));
assert.ok(process.env.BACKEND_ROOT, 'Set BACKEND_ROOT to the integrated Python repository');
const server = spawn('python3', ['-u', '-c', 'import sys; sys.path.insert(0,sys.argv[1]); from serve import create_server; s=create_server(sys.argv[2],0); print(s.server_port,flush=True); s.serve_forever()', resolve(frontend, 'map-demo'), process.env.BACKEND_ROOT], { stdio: ['ignore', 'pipe', 'pipe'] });
let stderr = '', browser;
server.stderr.on('data', data => { stderr = (stderr + data).slice(-6000); });
const lines = createInterface({ input: server.stdout }), checks = [];
try {
  const [port] = await Promise.race([once(lines, 'line'), once(server, 'exit').then(() => { throw new Error(stderr); }), new Promise((_, reject) => setTimeout(() => reject(new Error('Server startup timeout')), 15000).unref())]);
  const origin = `http://127.0.0.1:${port}`, url = `${origin}/`;
  const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright');
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH, args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  const page = await context.newPage(), errors = [], external = new Set(), calls = [];
  page.on('pageerror', e => errors.push(e.message));
  page.on('request', request => { const url = request.url(); if (url.startsWith('http') && !url.startsWith(origin)) external.add(new URL(url).hostname); if (url.includes('/api/')) calls.push({ path: new URL(url).pathname, method: request.method() }); });
  await page.route('**/map-demo/simulator.js', async route => route.fulfill({ contentType: 'text/javascript', body: `${await readFile(resolve(frontend, 'map-demo/simulator.js'), 'utf8')}\nwindow.inspectFleet = () => map; window.advanceForTest = () => { pause(); return mutate('/api/step', { minutes: 1 }, true); };` }));
  await page.coverage.startJSCoverage({ resetOnNavigation: false });
  const state = () => page.evaluate(() => fetch('/api/state').then(r => r.json()));
  const idle = () => page.waitForFunction(() => !document.querySelector('#reset').disabled, {}, { timeout: 40000 });
  const setup = async () => { if (await page.locator('#configuration-panel').isHidden()) await page.locator('#configuration').click(); };
  const ready = async () => { await page.locator('.truck-marker').first().waitFor({ timeout: 45000 }); await idle(); };
  const capture = async name => {
    await page.evaluate(async () => {
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      await Promise.all([...document.querySelectorAll('.surface:not([hidden])')].flatMap(el => el.getAnimations()).map(a => a.finished.catch(() => {})));
    });
    await page.screenshot({ path: resolve(frontend, `tests/evidence/simulator-${name}.png`) });
  };
  const response = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 });
  assert.match(response.headers()['content-security-policy'], /connect-src 'self' https:\/\/tiles.openfreemap.org/);
  await ready();
  assert.deepEqual(await page.locator('nav[aria-label="Workspace"] button').allTextContents(), ['Locations', 'Trucks', 'Roads']);
  assert.equal(await page.locator('#algorithm, #compare, #step, #close-planned').count(), 0, 'the product has no algorithm lab controls');
  let initial = await state();
  assert.equal(initial.scenario.id, 'manhattan_downtown');
  assert.equal(await page.locator('.truck-marker').count(), initial.vehicles.length);
  assert.equal(await page.locator('.station-marker').count(), initial.scenario.stations.length);
  assert.match(await page.locator('#dispatch .model-note').innerText(), /Simulated fleet/);
  const rendering = await page.evaluate(() => ({ features: inspectFleet().map.queryRenderedFeatures().length, shared: inspectFleet().overlay.getCanvas() === inspectFleet().map.getCanvas(), paths: inspectFleet().planned.length, coordinate: inspectFleet().markers.values().next().value.getLngLat().toArray(),
    buildingVisibility: inspectFleet().map.getStyle().layers.filter(l => l['source-layer'] === 'building').map(l => l.layout?.visibility),
    overlayLayers: inspectFleet().overlay._deck.props.layers.map(l => l.id) }));
  assert.ok(rendering.features > 100); assert.equal(rendering.shared, true); assert.ok(rendering.paths > 0);
  assert.ok(rendering.coordinate[0] < -74 && rendering.coordinate[1] > 40.707);
  assert.ok(rendering.buildingVisibility.every(visibility => visibility === 'none'));
  assert.equal(rendering.overlayLayers.includes('buildings'), false);
  checks.push('Real Python state, geographic OSM network, real tiles and shared deck.gl canvas');

  await page.waitForFunction(() => inspectFleet().map.isSourceLoaded('simulation-roads'));
  const streetPoint = await page.evaluate(() => {
    const fleet = inspectFleet();
    for (const edge of fleet.network.edges.values()) {
      const a = edge.path[0], b = edge.path[1], point = fleet.map.project([(a[0] + b[0]) / 2, (a[1] + b[1]) / 2]);
      if (point.x > 380 && point.x < 1050 && point.y > 350 && point.y < 700 && document.elementFromPoint(point.x, point.y)?.tagName === 'CANVAS') return { x: point.x, y: point.y };
    }
  });
  assert.ok(streetPoint);
  await page.mouse.click(streetPoint.x, streetPoint.y);
  await page.locator('#both-directions').waitFor();
  await page.locator('#close-details').click();

  let before = initial;
  let occupied;
  while (!occupied && ['ready', 'running'].includes(before.status) && before.minute < before.scenario.deadline_minutes) {
    await page.evaluate(() => advanceForTest()); await idle();
    const next = await state();
    assert.ok(next.minute > before.minute, 'the simulation clock advances');
    before = next;
    occupied = before.vehicles.find(v => v.edge_id && v.load > 0);
  }
  assert.ok(occupied, 'close a real road while its truck is carrying scooters');
  assert.match(await page.locator('#distance').innerText(), new RegExp(before.metrics.traveled_km.toFixed(2).replace('.', '\\.')));
  await capture('desktop');
  const streetName = before.scenario.edges.find(e => e.id === occupied.edge_id).name;
  await page.locator('#roads').click();
  await page.locator('#road-search').fill('no matching road 123');
  assert.equal(await page.locator('#street-list button').count(), 0);
  await page.locator('#road-search').fill(streetName);
  await capture('roads');
  await page.locator('#street-list').getByRole('button', {name: streetName, exact: true}).click();
  const streetEdges = before.scenario.edges.filter(e => e.name === streetName).map(e => e.id);
  await page.getByRole('button', {name:'Close street', exact:true}).click(); await idle();
  assert.deepEqual((await state()).closed.slice().sort(), streetEdges.sort());
  await page.getByRole('button', {name:'Reopen street', exact:true}).click(); await idle();
  assert.deepEqual((await state()).closed, []);
  await page.getByText('Individual sections', {exact:true}).click();
  await page.locator('#road-select').selectOption(occupied.edge_id);
  checks.push('Street search, whole-street closure and reopening reach the real graph');
  await page.locator('#both-directions').uncheck();
  await page.locator('[data-action="close-road"]').click(); await idle();
  let after = await state();
  assert.deepEqual(after.inventory, before.inventory);
  assert.deepEqual(after.vehicles.map(v => [v.id, v.load, v.edge_id, v.progress, v.eta]), before.vehicles.map(v => [v.id, v.load, v.edge_id, v.progress, v.eta]));
  assert.ok(after.closed.includes(occupied.edge_id));
  assert.equal(await page.locator('#both-directions').isChecked(), false, 'road direction preference survives a mutation');
  await page.locator('#traffic-options > summary').click();
  await page.locator('#traffic-factor').fill('2');
  await page.getByRole('button', { name: 'Apply traffic' }).click(); await idle();
  assert.equal(await page.locator('#both-directions').isChecked(), false);
  assert.equal((await state()).vehicles.find(v => v.id === occupied.id).eta, occupied.eta);
  await capture('closure');
  await page.locator('[data-action="open-road"]').click(); await idle();
  assert.equal((await state()).closed.includes(occupied.edge_id), false);
  checks.push('Entered-edge closure/traffic/reopen preserve actual load, position, inventory and committed ETA');

  await page.locator('#close-details').click();
  await page.locator('#speed').selectOption('4');
  await page.locator('#play').click();
  await page.waitForFunction(start => Number(document.querySelector('#map-host').dataset.minute) >= start + .5, before.minute);
  await page.locator('#play').click(); await idle();
  const paused = await state();
  await page.waitForTimeout(500);
  assert.equal((await state()).minute, paused.minute);
  await page.locator('.truck-marker').first().focus(); await page.keyboard.press('Enter');
  await page.locator('[data-action="executed"]').click();
  await page.getByText('Travel record', { exact: true }).click();
  assert.match(await page.locator('#details-content').innerText(), /Entry min/);
  const downloadWait = page.waitForEvent('download');
  await page.locator('[data-action="export-route"]').click();
  const routeCSV = await readFile(await (await downloadWait).path(), 'utf8');
  assert.match(routeCSV, /Actual duration minutes/); assert.match(routeCSV, /road/);
  await capture('ledger');
  checks.push('Play/pause/speed, keyboard vehicle selection and actual execution CSV');

  await page.locator('#close-details').click();
  await page.locator('.station-marker.deficit').first().focus(); await page.keyboard.press('Enter');
  assert.match(await page.locator('#details-content').innerText(), /Shortage/);
  const inspected = await state();
  await page.locator('[data-action="edit-scooters"]').click();
  const selectedPoint = await page.locator('#point-select').inputValue();
  assert.ok(selectedPoint);
  const stock = Number(await page.locator('#point-available').inputValue());
  await page.getByRole('button', { name: 'Add one scooter', exact: true }).focus();
  await page.keyboard.press('Enter');
  assert.equal(Number(await page.locator('#point-available').inputValue()), stock + 1);
  await page.getByRole('button', { name: 'Remove one scooter', exact: true }).click();
  assert.equal(Number(await page.locator('#point-available').inputValue()), stock);
  await page.locator('#cancel-points').click();
  assert.deepEqual(await state(), inspected);
  await page.locator('#timing').click();
  const metricsText = await page.locator('#details-content').innerText();
  for (const label of ['To redistribute', 'Estimated time left', 'Trucks driving', 'Actual distance', 'Planned total distance']) assert.ok(metricsText.includes(label));
  assert.doesNotMatch(metricsText, /[Ss]olver|[Ll]atency|[Mm]akespan|[Bb]enchmark/);
  assert.equal(await page.locator('[data-action="export-state"]').count(), 0);
  await capture('metrics');
  checks.push('Business overview shows actual inventory, work remaining and clearly labeled distance');

  await page.locator('#close-details').click();
  await page.locator('#fleet').click();
  await page.getByRole('button', {name:'Change fleet size'}).click();
  assert.equal(await page.locator('#fleet-size').evaluate(el => el === document.activeElement), true);
  const beforeSettings = await state();
  await page.locator('#period').selectOption('night');
  assert.deepEqual(await state(), beforeSettings, 'selecting settings does not reset or mutate the run');
  await page.locator('#close-configuration').click(); await setup();
  assert.equal(await page.locator('#period').inputValue(), beforeSettings.scenario.period, 'closing discards uncommitted settings');
  await page.locator('#period').selectOption('night');
  await page.locator('#fleet-size').fill('12');
  await capture('settings');
  await page.locator('#apply-plan').click(); await idle();
  let changed = await state(); assert.equal(changed.minute, 0); assert.equal(changed.scenario.period, 'night');
  assert.equal(changed.vehicles.length, 12);
  assert.equal(await page.locator('.truck-marker').count(), 12);
  assert.match(await page.locator('#scenario-title').innerText(), /12 trucks/);
  assert.deepEqual(Object.fromEntries(changed.scenario.stations.map(s => [s.id, s.target])), changed.scenario.target_profiles.night);
  const catalog = await page.evaluate(() => fetch('/api/scenarios').then(r => r.json()));
  assert.equal(changed.algorithm, catalog.default_algorithm);
  assert.equal(catalog.scenarios.find(c=>c.id === changed.scenario.id).fleet_size, 3, 'preset keeps its original fleet');
  assert.equal(await page.locator('#configuration-panel').isHidden(), true);
  await setup(); await page.locator('#scenario').selectOption('manhattan_hard');
  assert.deepEqual(await state(), changed);
  await page.locator('#apply-plan').click(); await idle();
  assert.equal(await page.locator('.truck-marker').count(), 5);
  assert.equal(calls.some(c => c.path === '/api/benchmark'), false);
  checks.push('Draft fleet size, real 12-truck dispatch and unchanged 5-truck course preset');

  await page.setViewportSize({ width: 390, height: 844 });
  await page.locator('#fit').click();
  await page.waitForTimeout(600);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  const dispatch = await page.locator('#dispatch').boundingBox(), nav = await page.locator('.maplibregl-ctrl-top-right').boundingBox();
  assert.ok(dispatch.x + dispatch.width < nav.x);
  await capture('mobile');
  await page.locator('#fleet').click(); await page.locator('[data-vehicle]').first().click();
  await capture('mobile-inspector');
  await page.locator('#close-details').click();
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.evaluate(() => advanceForTest()); await idle();
  assert.equal(Number(await page.locator('#map-host').getAttribute('data-minute')), (await state()).minute);
  checks.push('Mobile map-first controls, keyboard paths, no overflow and reduced-motion step');

  const confirmed = await state();
  await page.route('**/api/step', route => route.fulfill({ status: 503, contentType: 'application/json', body: '{"error":"Test service interruption"}' }));
  await page.evaluate(() => advanceForTest());
  await page.locator('#notice-text').filter({ hasText: 'Test service interruption' }).waitFor();
  assert.equal(await page.locator('#play').isDisabled(), true);
  await page.unroute('**/api/step');
  await page.locator('#reconnect').click(); await idle();
  assert.deepEqual(await state(), confirmed);
  await page.route('**/api/step', route => route.fulfill({ status: 503, contentType: 'application/json', body: '{"error":"Second test interruption"}' }));
  await page.evaluate(() => advanceForTest());
  await page.locator('#notice-text').filter({ hasText: 'Second test interruption' }).waitFor();
  await page.unroute('**/api/step');
  await page.route('**/api/state', async route => route.fulfill({ contentType: 'application/json', body: JSON.stringify({ ...confirmed, scenario: { ...confirmed.scenario, nodes: confirmed.scenario.nodes.map(n => ({ ...n, longitude: null })) } }) }));
  await page.locator('#reconnect').click();
  await page.locator('#notice-text').filter({ hasText: 'no valid geographic coordinates' }).waitFor();
  assert.match(await page.locator('#minute').innerText(), /1 min/);
  await page.unroute('**/api/state');
  await page.locator('#reconnect').click(); await idle();
  checks.push('Failed writes and invalid geography stop playback; reconnect preserves live state');

  await page.locator('#speed').selectOption('4');
  await page.locator('#play').click();
  try { await page.waitForFunction(() => document.querySelector('#run-status').textContent === 'Complete', {}, { timeout: 60000 }); }
  catch (error) { console.error(JSON.stringify({ state: await state(), status: await page.locator('#run-status').innerText(), notice: await page.locator('#notice-text').innerText() })); throw error; }
  const completed = await state();
  assert.equal(completed.metrics.remaining, 0);
  assert.ok(completed.vehicles.every(v => v.load === 0 && !v.edge_id));
  assert.equal(await page.locator('#play').isDisabled(), true);
  assert.equal(await page.locator('.station-marker.balanced').count(), completed.scenario.stations.length);
  const balancedTarget = await page.locator('.station-marker.balanced').first().boundingBox();
  const balancedSymbol = await page.locator('.station-marker.balanced .station-symbol').first().boundingBox();
  assert.ok(balancedTarget.width >= 44 && balancedTarget.height >= 44, 'quiet station symbols retain touch targets');
  assert.ok(balancedSymbol.width >= 30 && balancedSymbol.width < balancedTarget.width, 'balanced stations keep a recognizable scooter inside a full touch target');
  assert.equal(await page.locator('.station-marker.balanced svg.scooter-icon').count(), completed.scenario.stations.length);
  await setup();
  await page.getByText('Restart current plan', { exact: true }).click();
  await page.locator('#reset').click(); await idle();
  assert.equal((await state()).minute, 0);
  assert.equal(await page.locator('#play').isDisabled(), false);
  checks.push('Actual completion balances every station and empties every van; reset starts a new run');

  assert.deepEqual(errors, []);
  assert.deepEqual([...external], ['tiles.openfreemap.org']);
  const coverage = {};
  for (const entry of await page.coverage.stopJSCoverage()) {
    if (!entry.source || !/\/(simulator|panels|fleet-map|geographic)\.js$/.test(entry.url)) continue;
    const bytes = new Uint8Array(entry.source.length);
    for (const range of entry.functions.flatMap(fn => fn.ranges).sort((a, b) => (b.endOffset - b.startOffset) - (a.endOffset - a.startOffset))) bytes.fill(range.count > 0 ? 1 : 0, range.startOffset, range.endOffset);
    coverage[new URL(entry.url).pathname] = Math.round(1000 * bytes.reduce((a, b) => a + b, 0) / bytes.length) / 10;
  }
  await writeFile(resolve(frontend, 'tests/evidence/simulator-browser-report.json'), JSON.stringify({ actualBackend: true, mockedRenderer: false, checks, rendering, errors, externalHosts: [...external], calls, sourceCoveragePercent: coverage }, null, 2) + '\n');
  checks.forEach(check => console.log(`PASS ${check}`));
} finally { await browser?.close(); lines.close(); server.kill('SIGTERM'); }
