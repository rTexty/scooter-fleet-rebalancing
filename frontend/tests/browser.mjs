import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { readFile, mkdir, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { resolve, extname, sep } from 'node:path';
import { makeSnapshot, makeResults, catalog } from './fixture.mjs';

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright');
const root = fileURLToPath(new URL('../', import.meta.url));
const evidence = resolve(root, 'tests/evidence');
await mkdir(evidence, { recursive: true });
const server = createServer(async (req, res) => {
  const pathname = new URL(req.url, 'http://127.0.0.1').pathname;
  const file = resolve(root, `.${pathname === '/' ? '/index.html' : pathname}`);
  if (!file.startsWith(`${root.replace(/\/$/, '')}${sep}`)) { res.writeHead(403).end(); return; }
  try { res.setHeader('Content-Type', ({ '.html': 'text/html', '.css': 'text/css', '.js': 'text/javascript', '.svg': 'image/svg+xml' })[extname(file)] ?? 'application/octet-stream'); res.end(await readFile(file)); }
  catch { res.writeHead(404).end('Not found'); }
});
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
const url = `http://127.0.0.1:${server.address().port}`;
const browser = await chromium.launch({ headless: true, ...(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {}) });
const page = await browser.newPage({ viewport: { width: 1440, height: 1100 }, acceptDownloads: true });
await page.coverage.startJSCoverage({ resetOnNavigation: false });
const coverageEntries = [];
async function reloadWithCoverage() {
  coverageEntries.push(...await page.coverage.stopJSCoverage());
  await page.coverage.startJSCoverage({ resetOnNavigation: true });
  await page.reload();
}

let state = makeSnapshot(), failNextStep = false;
const calls = [], errors = [], external = [];
page.on('pageerror', error => errors.push(error.message));
page.on('request', req => { if (!req.url().startsWith(url)) external.push(req.url()); });
await page.route('**/api/**', async route => {
  const path = new URL(route.request().url()).pathname, body = route.request().postDataJSON();
  calls.push({ path, body });
  if (path === '/api/step' && failNextStep) { failNextStep = false; await route.fulfill({ status: 503, json: { error: 'Test service interrupted' } }); return; }
  let data;
  if (path === '/api/scenarios') data = catalog;
  if (path === '/api/state') data = state;
  if (path === '/api/reset') state = data = makeSnapshot(0, body);
  if (path === '/api/step') state = data = makeSnapshot(state.minute + body.minutes, { ...state, period: state.scenario.period });
  if (path === '/api/event') {
    const closed = body.kind === 'close' ? [...new Set([...state.closed, ...body.edge_ids])] : body.kind === 'open' ? state.closed.filter(id => !body.edge_ids.includes(id)) : state.closed;
    const traffic = body.kind === 'traffic' ? { ...state.traffic, ...Object.fromEntries(body.edge_ids.map(id => [id, body.factor])) } : state.traffic;
    const incidents = [...state.incidents, { minute: state.minute, kind: body.kind, edge_ids: body.edge_ids, latency_ms: 1.1, mode: 'repair', old_routes: state.routes, new_routes: [], delta_km: 2, delta_minutes: 4 }];
    const updated = makeSnapshot(state.minute, { ...state, period: state.scenario.period, closed, traffic, incidents });
    state = data = { ...updated, incidents: incidents.map((incident, index) => index === incidents.length - 1 ? { ...incident, new_routes: updated.routes, delta_km: updated.metrics.planned_distance_km - state.metrics.planned_distance_km, delta_minutes: updated.metrics.planned_makespan_minutes - state.metrics.planned_makespan_minutes } : incident) };
  }
  if (path === '/api/benchmark') data = makeResults(body);
  await route.fulfill({ status: data ? 200 : 404, json: data ?? { error: 'Unknown endpoint' } });
});
const waitReady = () => page.waitForFunction(() => !document.querySelector('#step').disabled);
const capture = async name => {
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: resolve(evidence, `${name}.png`), fullPage: true });
};
const check = message => console.log(`PASS ${message}`);

try {
  await page.goto(url);
  await waitReady();
  assert.equal(await page.locator('.truck-marker').count(), 4);
  assert.equal(await page.locator('.station-marker').count(), 25);
  assert.equal(await page.locator('.city-block').count(), 16);
  assert.match(await page.locator('#metrics').innerText(), /Scooters remaining/);
  assert.match(await page.locator('#metrics').innerText(), /Actual distance/);
  assert.match(await page.locator('#metrics>div').nth(2).innerText(), /0 km/);
  assert.deepEqual(await page.locator('#operation-facts dd').allTextContents(), ['2 min', '28 min', '12 scooters', '1 / 4', '1×', 'No events']);
  assert.equal(await page.locator('.station-marker.deficit').count(), 5);
  assert.equal(await page.locator('.station-marker.balanced').count(), 10);
  assert.equal(external.length, 0);
  await capture('desktop');
  assert.equal(await page.locator('.station-label').evaluateAll(labels => {
    const boxes = labels.filter(label => getComputedStyle(label).visibility !== 'hidden').map(label => label.getBoundingClientRect());
    return boxes.every((box, index) => boxes.slice(index + 1).every(other => box.right <= other.left || box.left >= other.right || box.bottom <= other.top || box.top >= other.bottom));
  }), true, 'map labels do not collide');
  check('service-only data, four fleet colors, actual marker counts, 16 graph blocks, no external requests');

  await page.locator('#step').click();
  await waitReady();
  assert.equal(state.minute, 1);
  assert.match(await page.locator('#metrics>div').nth(2).innerText(), /0.5 km/);
  assert.match(await page.locator('#inspector-content').innerText(), /Arrival at[\s\S]*4 min from start/);
  assert.match(await page.locator('#inspector-content').innerText(), /Next junction at 2 min/);
  assert.match(await page.locator('#inspector-content').innerText(), /In 3 min/);
  await page.locator('[data-sheet="executed"]').click();
  assert.match(await page.locator('#route-table').innerText(), /In progress/);
  await page.locator('[data-sheet="remaining"]').click();
  const marker = page.locator('.truck-marker[data-id="van-01"]');
  const before = await marker.getAttribute('transform');
  const stock = { ...state.inventory };
  await page.getByRole('button', { name: /Inspect this road/ }).click();
  await page.getByRole('button', { name: 'Close road', exact: true }).click();
  await waitReady();
  assert.deepEqual(calls.at(-1), { path: '/api/event', body: { kind: 'close', edge_ids: ['n11_n21', 'n21_n11'] } });
  assert.equal(await marker.getAttribute('transform'), before);
  assert.equal(state.vehicles[0].load, 6);
  assert.deepEqual(state.inventory, stock);
  await capture('closure');
  check('closure sends both directed IDs and preserves six onboard, inventory and entered-edge position');

  await page.locator('#road-select').selectOption('n21_n31');
  await page.getByRole('button', { name: 'Close road', exact: true }).click();
  await waitReady();
  assert.deepEqual(state.routes[0].stops[0].edge_ids, ['n21_n22', 'n22_n32', 'n32_n31']);
  await page.locator('.repair-comparison summary').click();
  assert.match(await page.locator('.repair-comparison').innerText(), /n21_n22/);
  assert.doesNotMatch(await page.locator('.repair-comparison').innerText(), /van-02/);
  await capture('reroute');
  await page.locator('#both-directions').uncheck();
  await page.locator('#road-factor').fill('0');
  const count = calls.length;
  await page.getByRole('button', { name: 'Apply traffic', exact: true }).click();
  assert.equal(calls.length, count);
  await page.locator('#road-factor').fill('1.75');
  await page.getByRole('button', { name: 'Apply traffic', exact: true }).click();
  await waitReady();
  assert.deepEqual(calls.at(-1).body, { kind: 'traffic', edge_ids: ['n21_n31'], factor: 1.75 });
  assert.match(await page.locator('#operation-facts').innerText(), /1–1.75×/);
  assert.match(await page.locator('#operation-facts').innerText(), /1.1 ms/);
  await page.getByRole('button', { name: 'Reopen', exact: true }).click();
  await waitReady();
  assert.equal(state.closed.includes('n21_n31'), false);
  assert.match(await page.locator('.repair-comparison').innerText(), /Before \/ after routes/);
  await page.locator('#close-planned').click();
  await waitReady();
  assert.equal(calls.at(-1).body.kind, 'close');
  assert.equal(calls.at(-1).body.edge_ids.includes('n21_n31'), true);
  const openBefore = state.scenario.edges.filter(edge => !state.closed.includes(edge.id)).map(edge => edge.id);
  await page.locator('#close-random').click();
  await waitReady();
  assert.equal(openBefore.includes(calls.at(-1).body.edge_ids[0]), true);
  check('remaining path reflects rerouting; traffic validation, absolute multiplier and one-direction reopening work');

  await page.locator('[data-roster="stations"]').click();
  await page.locator('#search').fill('East campus');
  await page.getByRole('button', { name: 'Inspect station East campus', exact: true }).click();
  assert.match(await page.locator('#inspector-content').innerText(), /East campus/);
  assert.match(await page.locator('#inspector-content').innerText(), /Actual stock/);
  await page.locator('#search').fill('');
  await page.locator('[data-roster="fleet"]').click();
  await page.getByRole('button', { name: 'Inspect vehicle van-01', exact: true }).click();
  const routeDownload = page.waitForEvent('download');
  await page.locator('#export-route').click();
  const downloaded = await routeDownload;
  assert.match(await readFile(await downloaded.path(), 'utf8'), /projected_load/);
  await page.locator('[data-inspector="solver"]').click();
  await page.locator('#show-expanded').check();
  assert.equal(await page.locator('.solver-chart').count(), 1);
  await capture('solver');
  check('meaningful station names, inventory inspection, actual route CSV and solver history');

  await page.locator('#speed').selectOption('4');
  const nextStep = page.waitForResponse(response => response.url().endsWith('/api/step'));
  await page.getByRole('button', { name: 'Play', exact: true }).click();
  await nextStep;
  await page.getByRole('button', { name: 'Pause', exact: true }).click();
  await waitReady();
  assert.equal(await page.getByRole('button', { name: 'Play', exact: true }).isEnabled(), true);
  await page.locator('#period').selectOption('evening');
  await waitReady();
  assert.equal(state.minute, 0);
  assert.equal(state.scenario.period, 'evening');
  await page.locator('#algorithm').selectOption('anneal');
  await waitReady();
  assert.equal(state.algorithm, 'anneal');
  await page.locator('#reset').click();
  await waitReady();
  assert.equal(state.minute, 0);
  check('play/pause, 4× speed, time-slot changes, strategy changes and reset');

  for (let index = 0; index < 4; index++) { await page.locator('#step').click(); await waitReady(); }
  await page.locator('[data-sheet="executed"]').click();
  assert.match(await page.locator('#route-table').innerText(), /service-1/);
  assert.equal(await page.locator('#route-table tbody tr').count(), 3);
  assert.match(await page.locator('#route-table').innerText(), /Actual duration/);
  await capture('execution-ledger');
  const executedDownload = page.waitForEvent('download');
  await page.locator('#export-route').click();
  const executedCsv = await readFile(await (await executedDownload).path(), 'utf8');
  assert.match(executedCsv, /actual_duration_minutes,entered_distance_km/);
  assert.match(executedCsv, /road,Completed,n11_n21,n11,n21,,,0,2,2,1,,,6/);
  assert.match(executedCsv, /service,Completed,,,,s8,service-1,4,4,0,0,0,6,0/);
  const snapshotDownload = page.waitForEvent('download');
  await page.locator('#export-state').click();
  assert.equal(JSON.parse(await readFile(await (await snapshotDownload).path(), 'utf8')).minute, 4);
  await page.locator('[data-sheet="remaining"]').click();
  await page.locator('#clear-selection').click();
  assert.match(await page.locator('#inspector-content').innerText(), /Network overview/);
  const originalBox = await page.locator('#network').getAttribute('viewBox');
  await page.locator('#zoom-in').click();
  assert.notEqual(await page.locator('#network').getAttribute('viewBox'), originalBox);
  await page.locator('#zoom-out').click();
  await page.locator('#fit-map').click();
  assert.equal(await page.locator('#network').getAttribute('viewBox'), originalBox);
  await page.locator('#reset').click();
  await waitReady();
  check('executed service ledger, both CSV modes, full snapshot export, overview and zoom/fit');

  await page.locator('[data-view="benchmarks"]').click();
  await page.locator('#benchmark-seeds').fill('0, 17');
  await page.locator('#run-benchmark').click();
  await page.waitForFunction(() => !document.querySelector('#export-benchmark').disabled);
  assert.equal(await page.locator('#benchmark-table tbody tr').count(), 6);
  assert.match(await page.locator('#benchmark-table').innerText(), /Incomplete/);
  assert.equal(state.minute, 0);
  const benchmarkDownload = page.waitForEvent('download');
  await page.locator('#export-benchmark').click();
  assert.equal(JSON.parse(await readFile(await (await benchmarkDownload).path(), 'utf8')).results.length, 6);
  await capture('benchmarks');
  check('same-scenario, same-seed comparison, non-success outcomes, preserved simulation and exact JSON export');

  await page.locator('[data-view="operations"]').click();
  await page.setViewportSize({ width: 1920, height: 1080 });
  await page.locator('#projector').click();
  assert.equal(await page.locator('.roster').isVisible(), false);
  await capture('projector');
  assert.equal(await page.locator('#play').evaluate(element => element.getBoundingClientRect().bottom <= innerHeight), true, '1080p projector controls fit');
  await page.setViewportSize({ width: 1280, height: 720 });
  await capture('projector-720');
  assert.equal(await page.locator('#play').evaluate(element => element.getBoundingClientRect().bottom <= innerHeight), true, '720p projector controls fit');
  await page.locator('#projector').click();
  for (const [width, height, name] of [[768, 1024, 'tablet'], [390, 844, 'mobile']]) {
    await page.setViewportSize({ width, height });
    await page.emulateMedia({ reducedMotion: 'reduce' });
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, `${name} page overflow`);
    await capture(name);
  }
  await page.locator('[data-inspector="details"]').click();
  await page.getByRole('button', { name: 'Inspect vehicle van-01', exact: true }).click();
  await page.locator('#step').click();
  await waitReady();
  assert.equal(state.minute, 1);
  check('projector mode, 768px and 390px layouts, no page overflow and reduced-motion stepping');

  await page.setViewportSize({ width: 1440, height: 1100 });
  failNextStep = true;
  await page.locator('#step').click();
  await page.locator('#notice').waitFor({ state: 'visible' });
  assert.match(await page.locator('#notice').innerText(), /Test service interrupted/);
  assert.equal(state.minute, 1);
  assert.equal(await page.locator('#play').isDisabled(), true);
  await capture('service-error');
  await page.locator('#reconnect').click();
  await waitReady();
  assert.equal(state.minute, 1);
  assert.equal(await page.locator('#notice').isVisible(), false);
  await page.locator('#network').focus();
  await page.keyboard.press('Tab');
  assert.equal(await page.evaluate(() => document.activeElement?.getAttribute('role')), 'button');
  await page.keyboard.press('Enter');
  assert.equal(await page.locator('#road-form').count(), 1);
  assert.deepEqual(errors, []);
  assert.deepEqual(external, []);
  check('service failure preserves last state, pauses writes, reconnects without reset, keyboard road inspection, zero console errors');
  state = { ...makeSnapshot(1), status: 'incomplete', closed: ['n10_n00', 'n01_n00'] };
  await reloadWithCoverage();
  await page.locator('.station-marker.inaccessible').waitFor();
  assert.match(await page.locator('#run-status').innerText(), /Unresolved demand/);
  assert.match(await page.locator('#operation-facts').innerText(), /Unresolved/);
  assert.equal(await page.locator('.station-marker.inaccessible[data-id="s0"]').count(), 1);
  await page.locator('.station-marker[data-id="s0"] .station-ring').click();
  assert.match(await page.locator('#inspector-content').innerText(), /Inaccessible/);
  assert.match(await page.locator('#inspector-content').innerText(), /6 scooters needed/);
  assert.match(await page.locator('#inspector-content').innerText(), /No open directed path/);
  assert.equal(await page.locator('.station-marker.balanced').count(), 10);
  assert.equal(await page.locator('#play').isDisabled(), true);
  await capture('incomplete-inventory');
  await page.locator('.station-marker[data-id="s1"] .station-ring').click();
  assert.match(await page.locator('#inspector-content').innerText(), /Unresolved/);
  await page.setViewportSize({ width: 390, height: 844 });
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  await capture('incomplete-mobile');
  state = { ...state, metrics: { ...state.metrics, traveled_km: undefined }, vehicles: state.vehicles.map(vehicle => ({ ...vehicle, destination_eta: undefined })) };
  await reloadWithCoverage();
  await page.locator('.station-marker.inaccessible').waitFor();
  assert.match(await page.locator('#metrics>div').nth(2).innerText(), /Committed distance[\s\S]*1 km/);
  assert.match(await page.locator('#inspector-content').innerText(), /Arrival at[\s\S]*— min from start/);
  assert.doesNotMatch(await page.locator('#inspector-content').innerText(), /In 1 min · destination/);
  check('incomplete inventory keeps real residuals, distinguishes unreachable from unresolved, and never shows a zero completion estimate');
  const offline = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  await offline.goto(url);
  await offline.locator('#notice').waitFor({ state: 'visible' });
  assert.equal(await offline.locator('#play').isDisabled(), true);
  assert.equal(await offline.locator('.truck-marker').count(), 0);
  assert.equal(await offline.locator('#map-empty').isVisible(), true);
  assert.equal((await offline.locator('#metrics dd').allTextContents()).every(text => text.includes('—')), true);
  await offline.screenshot({ path: resolve(evidence, 'no-service.png'), fullPage: true });
  await offline.close();
  check('missing service shows an honest empty state with no production fixture or fabricated metrics');
  const sourceCoverage = new Map();
  coverageEntries.push(...await page.coverage.stopJSCoverage());
  for (const entry of coverageEntries.filter(entry => entry.url.startsWith(url) && entry.source)) {
    const covered = new Uint8Array(entry.source.length);
    const ranges = entry.functions.flatMap(fn => fn.ranges).sort((a, b) => (b.endOffset - b.startOffset) - (a.endOffset - a.startOffset));
    for (const range of ranges) covered.fill(range.count > 0 ? 1 : 0, range.startOffset, range.endOffset);
    const file = new URL(entry.url).pathname, previous = sourceCoverage.get(file);
    sourceCoverage.set(file, previous ? covered.map((value, index) => value || previous[index]) : covered);
  }
  const coverage = [...sourceCoverage].map(([file, covered]) => {
    const used = covered.reduce((sum, count) => sum + count, 0);
    return { file, sourceUnits: covered.length, coveredSourceUnits: used, percent: Math.round(used / covered.length * 1000) / 10 };
  });
  console.log('Browser V8 source coverage', JSON.stringify(coverage));
  await writeFile(resolve(evidence, 'browser-report.json'), JSON.stringify({ fixture: true, viewportChecks: [1440, 768, 390], errors, externalRequests: external, calls, checksPassed: 11, coverage }, null, 2));
} finally {
  await browser.close();
  await new Promise(resolve => server.close(resolve));
}
