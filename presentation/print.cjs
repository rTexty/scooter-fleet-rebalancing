// PDF export is a development tool. The dispatcher has no Node dependencies.
const {chromium} = require('playwright');
const {pathToFileURL} = require('node:url');
async function print() {
  const [source, target, binary] = process.argv.slice(2);
  const browser = await chromium.launch({headless: true, ...(binary ? {executablePath: binary} : {})});
  try {
    const page = await browser.newPage({viewport: {width: 1280, height: 720}});
    await page.goto(pathToFileURL(source).href);
    await page.evaluate(() => document.fonts.ready);
    await page.pdf({path: target, preferCSSPageSize: true, printBackground: true});
  } finally { await browser.close(); }
}
print().catch(error => {console.error(error); process.exitCode = 1;});
