// Start Vite on127.0.0.1:8345 first. Uses only the synthetic fixture.
import {chromium} from '@playwright/test';
import fs from 'node:fs';
const browser=await chromium.launch({headless:true,channel:process.env.RML_TEST_BROWSER??(process.platform==='win32'?'msedge':'chromium')});
try {
  const context=await browser.newContext({viewport:{width:1440,height:1100}});
  const page=await context.newPage();
  const test=eval('('+fs.readFileSync(new URL('./logging-batch-browser-smoke.js',import.meta.url),'utf8')+')');
  console.log(JSON.stringify(await test(page,'http://127.0.0.1:8345/tests/fixtures/logging-batch.html')));
} finally {await browser.close()}
