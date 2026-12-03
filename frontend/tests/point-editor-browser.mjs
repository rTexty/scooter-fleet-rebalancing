import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { createInterface } from 'node:readline';
import { readFile, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { resolve } from 'node:path';

const frontend = fileURLToPath(new URL('../', import.meta.url));
const server = spawn('python3', ['-u', '-c', 'import sys; sys.path.insert(0,sys.argv[1]); from serve import create_server; s=create_server(sys.argv[2],0); print(s.server_port,flush=True); s.serve_forever()', resolve(frontend, 'map-demo'), process.env.BACKEND_ROOT], { stdio: ['ignore', 'pipe', 'pipe'] });
let stderr = '', browser;
server.stderr.on('data', data => { stderr = (stderr + data).slice(-6000); });
const lines = createInterface({ input: server.stdout }), checks = [];
try {
  const [port] = await Promise.race([once(lines, 'line'), once(server, 'exit').then(() => { throw new Error(stderr); }), new Promise((_, reject) => setTimeout(() => reject(new Error('Server startup timeout')), 15000).unref())]);
  const origin = `http://127.0.0.1:${port}`;
  const { chromium } = await import(process.env.PLAYWRIGHT_MODULE);
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH, args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } }), errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.route('**/map-demo/simulator.js', async route => route.fulfill({ contentType: 'text/javascript', body: `${await readFile(resolve(frontend, 'map-demo/simulator.js'), 'utf8')}\nwindow.inspectFleet = () => map; window.advanceForTest = () => { pause(); return mutate('/api/step', { minutes: 1 }, true); };` }));
  await page.coverage.startJSCoverage({ resetOnNavigation: false });
  const pointTools = async () => { if (!await page.locator('.point-tools').evaluate(el => el.open)) await page.locator('.point-tools > summary').click(); };
  const state = () => page.evaluate(() => fetch('/api/state').then(r => r.json()));
  const screenshot = async name => {
    await page.waitForFunction(() => inspectFleet().map.areTilesLoaded(), {}, { timeout: 30000 });
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    await page.screenshot({ path: resolve(frontend, `tests/evidence/points-${name}.png`) });
  };
  await page.goto(`${origin}/map-demo/`);
  await page.waitForFunction(() => !document.querySelector('#edit-points').disabled, {}, { timeout: 45000 });
  const original = await state();
  await page.locator('#edit-points').click();
  assert.equal(await page.locator('#play').isDisabled(), true);
  await pointTools(); await page.locator('#clear-points').click();
  assert.equal(await page.locator('#apply-points').isDisabled(), true);
  await page.evaluate(() => inspectFleet().map.jumpTo({ center: [-73.9, 40.8] }));
  await pointTools(); await page.locator('#center-point').click();
  await page.waitForFunction(() => document.querySelector('#point-status').textContent.includes('supported Lower Manhattan'));
  await page.keyboard.press('Escape');
  assert.deepEqual(await state(), original);
  checks.push('Cancel discards the draft without touching actual inventory, time or routes');

  await page.locator('#edit-points').click();
  await pointTools(); await page.locator('#clear-points').click();
  const add = async coordinate => {
    const position = await page.evaluate(coordinate => {
      const map = inspectFleet().map;
      map.jumpTo({ center: coordinate, zoom: 17, pitch: 0 });
      const p = map.project(coordinate); return { x: p.x, y: p.y };
    }, coordinate);
    const result = page.waitForResponse(r => r.url().endsWith('/api/point'));
    await page.mouse.click(position.x, position.y);
    assert.equal((await result).status(), 200);
    await page.locator('#point-form').waitFor();
    await page.waitForFunction(() => !document.querySelector('#point-status').textContent.includes('Finding'));
  };
  await add([-74.00703651111111, 40.71151104444445]);
  assert.match(await page.locator('#point-access').textContent(), /building side/);
  const minus = page.getByRole('button', { name: 'Remove one scooter', exact: true });
  const plus = page.getByRole('button', { name: 'Add one scooter', exact: true });
  assert.equal(await minus.isDisabled(), true);
  await plus.click(); await plus.click(); await minus.click();
  assert.equal(await page.locator('#point-available').inputValue(), '1');
  assert.equal(await page.locator('.draft-marker.selected .station-count').innerText(), '1');
  await page.locator('#point-available').fill('1000');
  assert.equal(await plus.isDisabled(), true);
  await page.locator('#point-available').fill('8');
  assert.match(await page.locator('#point-action').innerText(), /Pick up 8/);
  assert.equal(await page.locator('#apply-points').isDisabled(), true);
  await add([-74.0056147862069, 40.71091686896551]);
  await page.locator('#point-target').fill('8');
  await page.waitForFunction(() => inspectFleet().draftPreview?.planned.length > 0);
  assert.deepEqual(await state(), original, 'Route preview never changes the live run');
  assert.match(await page.locator('#point-action').innerText(), /Deliver 8/);
  assert.equal(await page.locator('#apply-points').isDisabled(), false);
  await page.locator('#point-target').fill('-1');
  assert.equal(await page.locator('#apply-points').isDisabled(), true);
  await page.locator('#point-target').fill('8');
  await page.waitForFunction(() => document.querySelector('#route-preview-status').textContent.startsWith('Route preview'));
  await screenshot('draft-desktop');
  const draft = await page.evaluate(() => inspectFleet().draft);
  assert.equal(draft.length, 2);
  assert.ok(draft.every(p => p.access.building_id));
  assert.ok(draft.every(p => Math.hypot(p.longitude - p.access.coordinate[0], p.latitude - p.access.coordinate[1]) > .00001));
  assert.deepEqual(await state(), original);
  checks.push('Map click previews actual OSM facade/road approach; point and van stop are distinct; quantities balance before applying');

  await page.route('**/api/layout', route => route.fulfill({ status: 400, contentType: 'application/json', body: JSON.stringify({ error: 'Test rejection: draft retained' }) }), { times: 1 });
  await page.locator('#apply-points').click();
  await page.waitForFunction(() => document.querySelector('#point-status').textContent.includes('draft retained'));
  assert.equal(await page.locator('#points-panel').isVisible(), true);
  assert.equal(await page.locator('.draft-marker').count(), 2);
  assert.deepEqual(await state(), original);

  await page.locator('#apply-points').click();
  await page.locator('#points-panel').waitFor({ state: 'hidden' });
  await page.waitForFunction(() => !document.querySelector('#play').disabled);
  const initial = await state();
  assert.equal(await page.locator('.truck-marker svg.truck-icon').count(), initial.vehicles.length);
  assert.equal(await page.locator('.station-marker svg.scooter-icon').count(), 2);
  assert.ok(await page.evaluate(() => inspectFleet().overlay._deck.props.layers.find(l => l.id === 'planned').props.data.length > 0));
  assert.equal(initial.scenario.id, 'custom_layout');
  assert.equal(initial.minute, 0);
  assert.equal(initial.scenario.stations.length, 2);
  const markers = await page.evaluate(() => {
    const f = inspectFleet(); return f.snapshot.scenario.stations.map(s => ({ id: s.id, coordinate: f.markers.get(`station:${s.id}`).getLngLat().toArray(), stop: f.network.nodes.get(s.node_id) }));
  });
  for (const [i, marker] of markers.entries()) {
    assert.deepEqual(marker.coordinate, [draft[i].longitude, draft[i].latitude]);
    assert.ok(Math.hypot(marker.coordinate[0] - marker.stop[0], marker.coordinate[1] - marker.stop[1]) > .00001);
  }
  await page.evaluate(() => advanceForTest());
  await page.waitForFunction(() => !document.querySelector('#reset').disabled);
  await screenshot('running');
  const finished = await page.evaluate(() => fetch('/api/step', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ minutes: 100 }) }).then(r => r.json()));
  assert.equal(finished.status, 'complete');
  assert.deepEqual(Object.values(finished.inventory), [0, 8]);
  assert.equal(finished.trace.filter(r => r.type === 'service').reduce((n, r) => n + r.pickup, 0), 8);
  assert.equal(finished.trace.filter(r => r.type === 'service').reduce((n, r) => n + r.drop, 0), 8);
  await page.reload();
  await page.waitForFunction(() => document.querySelector('#run-status').textContent === 'Complete');
  await page.locator('#fleet').click();
  const serviced = finished.trace.find(r => r.type === 'service').truck_id;
  await page.locator(`[data-vehicle="${serviced}"]`).click();
  await page.locator('[data-action="executed"]').click();
  assert.match(await page.locator('#details-content').innerText(), /Completed stops/);
  const downloading = page.waitForEvent('download');
  await page.locator('[data-action="export-route"]').click();
  const download = await downloading;
  const csv = await readFile(await download.path(), 'utf8');
  assert.ok(csv.includes(initial.scenario.stations[0].id));
  assert.ok(csv.includes(initial.scenario.stations[1].id));
  await screenshot('service-ledger');
  checks.push('Real backend executes pickup/dropoff, reload retains custom layout, actual route CSV contains both services');

  await page.locator('#close-details').click();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.locator('#edit-points').click();
  await page.locator('#point-select').selectOption(initial.scenario.stations[0].id);
  await page.locator('#point-available').fill('9');
  assert.equal(await page.locator('#apply-points').isDisabled(), true);
  await page.locator('#point-available').fill('8');
  const selectedPosition = await page.evaluate(() => {
    const f = inspectFleet(), marker = [...f.draftMarkers.values()].find(m => m.getElement().classList.contains('selected'));
    return { y: f.map.project(marker.getLngLat()).y, panelTop: document.querySelector('#points-panel').getBoundingClientRect().top, overviewBottom: document.querySelector('#dispatch').getBoundingClientRect().bottom };
  });
  assert.ok(selectedPosition.y > selectedPosition.overviewBottom && selectedPosition.y < selectedPosition.panelTop);
  const applyBox = await page.locator('#apply-points').boundingBox(), sheet = await page.locator('#points-panel').boundingBox();
  assert.ok(applyBox.y >= sheet.y && applyBox.y + applyBox.height <= sheet.y + sheet.height, 'Apply stays visible outside the scrolling editor');
  const targetBox = await page.locator('#point-target').boundingBox(), footer = await page.locator('.layout-summary').boundingBox();
  assert.ok(targetBox.y + targetBox.height <= footer.y, 'both quantity controls are visible above the pinned footer');
  await page.waitForFunction(() => document.querySelector('#route-preview-status').textContent.startsWith('Route preview'));
  await screenshot('mobile');
  const layout = await page.evaluate(() => ({ overflow: document.documentElement.scrollWidth > innerWidth, inputs: [...document.querySelectorAll('#point-form input')].map(e => ({ width: e.getBoundingClientRect().width, height: e.getBoundingClientRect().height })) }));
  assert.equal(layout.overflow, false);
  assert.ok(layout.inputs.every(r => r.width >= 64 && r.height >= 44));
  const hitTargets = await page.evaluate(() => [...document.querySelectorAll('#cancel-points, #apply-points, [data-adjust]')].map(el => {
    const r = el.getBoundingClientRect();
    return { label: el.getAttribute('aria-label') || el.textContent, reachable: el.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)) };
  }));
  assert.ok(hitTargets.every(t => t.reachable), JSON.stringify(hitTargets));
  await page.locator('#point-available').fill('');
  assert.equal(await page.locator('#apply-points').isDisabled(), true);
  await page.locator('.point-access-details > summary').click();
  await page.locator('#remove-point').click();
  assert.equal(await page.locator('.draft-marker').count(), 1);
  await pointTools(); await page.locator('#center-point').click();
  await page.waitForFunction(() => document.querySelectorAll('.draft-marker').length === 2);
  await page.keyboard.press('Escape');
  assert.equal(await page.locator('#points-panel').isHidden(), true);
  assert.deepEqual((await state()).inventory, finished.inventory);
  checks.push('390px editor has touch-sized inputs, no horizontal overflow, keyboard cancel preserves completed inventory');

  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.locator('#edit-points').click();
  await pointTools(); await page.locator('#clear-points').click();
  await add([-74.008, 40.711]);
  await page.locator('#point-available').fill('3');
  await add([-74.0065, 40.714]);
  await page.locator('#point-target').fill('3');
  await page.locator('#apply-points').click();
  await page.locator('#points-panel').waitFor({ state: 'hidden' });
  const replacement = await state();
  assert.notEqual(replacement.scenario.layout_revision, initial.scenario.layout_revision);
  const source = await page.evaluate(() => inspectFleet().map.getSource('simulation-roads').getData());
  assert.deepEqual(source.features.map(f => f.geometry.coordinates), replacement.scenario.edges.map(e => e.geometry));
  checks.push('Replacing an existing custom layout refreshes the clickable road network, even though its catalog ID stays the same');

  assert.deepEqual(errors, []);
  const covered = new Map(), coverage = {};
  for (const entry of await page.coverage.stopJSCoverage()) {
    if (!/point-editor|fleet-map|simulator\.js/.test(entry.url)) continue;
    const bytes = new Uint8Array(entry.source.length);
    for (const range of entry.functions.flatMap(fn => fn.ranges).sort((a, b) => (b.endOffset - b.startOffset) - (a.endOffset - a.startOffset))) bytes.fill(range.count > 0 ? 1 : 0, range.startOffset, range.endOffset);
    const path = new URL(entry.url).pathname, previous = covered.get(path);
    if (previous) bytes.forEach((value, i) => { bytes[i] = value || previous[i]; });
    covered.set(path, bytes);
    coverage[path] = Math.round(1000 * bytes.reduce((a, b) => a + b, 0) / bytes.length) / 10;
  }
  const report = { checks, errors, layout, coverage, finalInventory: finished.inventory, services: finished.trace.filter(r => r.type === 'service') };
  await writeFile(resolve(frontend, 'tests/evidence/point-editor-report.json'), JSON.stringify(report, null, 2) + '\n');
  console.log(JSON.stringify(report, null, 2));
} finally {
  await browser?.close();
  server.kill('SIGTERM'); lines.close();
}
