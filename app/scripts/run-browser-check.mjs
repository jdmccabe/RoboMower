import {chromium} from '@playwright/test';
import {readFile} from 'node:fs/promises';
import {resolve} from 'node:path';
import vm from 'node:vm';

const args = process.argv.slice(2), files = [];
let baseUrl;
for (let index = 0; index < args.length; index++) {
  if (args[index] === '--base-url') {
    if (baseUrl || !args[index + 1]) throw new Error('Supply one --base-url for a localhost static preview.');
    const target = new URL(args[++index]);
    if (!['http:', 'https:'].includes(target.protocol) || !['127.0.0.1', 'localhost', '[::1]'].includes(target.hostname)
        || target.username || target.password || target.pathname !== '/' || target.search || target.hash)
      throw new Error('Browser checks accept only a localhost preview origin.');
    baseUrl = target.origin;
  } else if (args[index].startsWith('--')) throw new Error('Unknown browser-check option.');
  else files.push(args[index]);
}
if (!files.length) throw new Error('Supply a browser check file, for example scripts/connection-browser-smoke.js');
const browser = await chromium.launch({channel:'chrome', headless:true});
try {
  const context = await browser.newContext();
  context.setDefaultTimeout(10000);
  context.setDefaultNavigationTimeout(15000);
  const page = await context.newPage();
  for (const file of files) {
    const source = await readFile(resolve(file), 'utf8');
    const run = vm.runInThisContext(`(${source}\n)`, {filename:file});
    console.log(JSON.stringify({check:file, result:await run(page,baseUrl)}));
  }
} finally {await browser.close();}
