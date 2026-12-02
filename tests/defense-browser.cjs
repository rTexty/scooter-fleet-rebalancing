// Run against a fresh local server. Requires Playwright only on the QA machine.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const origin = process.env.SWITCHYARD_URL || 'http://127.0.0.1:8765';
const out = process.env.SWITCHYARD_SHOTS || path.join(__dirname, '../presentation/backup');

async function run() {
  const browser = await chromium.launch({
    ...(process.env.CHROMIUM ? {executablePath: process.env.CHROMIUM} : {}),
    headless: true,
  });
  const errors = [];
  try {
    await fs.mkdir(out, {recursive: true});
    const page = await browser.newPage({viewport: {width: 1600, height: 1000}, deviceScaleFactor: 1});
    page.on('pageerror', err => errors.push(err.message));
    page.on('request', req => {
      if (/^https?:/.test(req.url()) && new URL(req.url()).origin !== new URL(origin).origin) {
        errors.push('External resource: ' + req.url());
      }
    });
    const read = async () => (await page.request.get(origin + '/api/state')).json();
    async function act(endpoint, operation) {
      const [response] = await Promise.all([page.waitForResponse(r => r.url().endsWith(endpoint) && r.request().method()==='POST'), operation()]);
      assert.equal(response.status(), 200, await response.text());
      return response.json();
    }
    await page.goto(origin);
    await page.waitForFunction(() => document.querySelectorAll('#map-vehicles [data-kind=vehicle]').length >= 2);
    await page.screenshot({path: path.join(out, 'operations.png')});
    await page.locator('.map-panel').screenshot({path: path.join(out, 'network.png')});
    await act('/api/reset', () => page.selectOption('#scenario','junction'));
    let state = await act('/api/step', () => page.click('#step'));
    assert.equal(state.minute,1);
    assert.equal(state.vehicles.find(v=>v.id==='v0').load,6);
    // Keyboard activation selects the actual SVG road hit target, also exercising accessibility.
    await page.locator('#network [data-kind=road][data-id=BD]').press('Enter');
    state = await act('/api/event', () => page.click('[data-event=close]'));
    assert.ok(state.closed.includes('BD') && state.closed.includes('DB'));
    assert.equal(state.vehicles.find(v=>v.id==='v0').edge_id,'AB');
    await page.screenshot({path:path.join(out,'incident.png')});
    for(let i=0; i<10 && state.status!=='complete'; i++) state=await act('/api/step',()=>page.click('#step'));
    assert.equal(state.status,'complete');
    assert.equal(state.metrics.remaining,0);
    assert.ok(Math.abs(state.metrics.distance_km-3.6)<1e-8);
    const before = await read();
    await page.click('[data-view=benchmarks]');
    for (const box of await page.locator('#benchmark-scenarios input').all()) await box.setChecked((await box.getAttribute('value'))==='junction');
    await page.fill('#benchmark-seeds','11');
    const result = await act('/api/benchmark',()=>page.click('#run-benchmark'));
    assert.ok(result.results.length && result.results.every(r=>r.metrics.valid && r.metrics.complete));
    assert.deepEqual((await read()).trace,before.trace);
    await page.locator('#benchmark-table table').waitFor();
    await page.screenshot({path:path.join(out,'benchmark.png')});
    const [download] = await Promise.all([page.waitForEvent('download'),page.click('#export-benchmark')]);
    assert.match(download.suggestedFilename(),/json$/);
    await page.click('[data-view=operations]');
    await act('/api/reset',()=>page.click('#reset'));
    await page.setViewportSize({width:390,height:844});
    await page.screenshot({path:path.join(out,'mobile.png'),fullPage:true});
    const overflow = await page.evaluate(()=>document.documentElement.scrollWidth > innerWidth+1);
    assert.equal(overflow,false,'Mobile document overflows horizontally');
    assert.deepEqual(errors,[]);
    console.log('PASS desktop, actual on-road closure and detour, export, benchmark isolation, reset and mobile layout');
  } finally { await browser.close(); }
}
run().catch(error=>{console.error(error);process.exitCode=1;});

