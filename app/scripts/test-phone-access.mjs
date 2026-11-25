import {chromium} from '@playwright/test'
import {spawn} from 'node:child_process'
import {existsSync,mkdtempSync,readFileSync,writeFileSync} from 'node:fs'
import {join,resolve} from 'node:path'
import {setTimeout as delay} from 'node:timers/promises'
import {fileURLToPath} from 'node:url'
import run from './phone-access-browser-smoke.js'

const app=fileURLToPath(new URL('../',import.meta.url))
if(!process.argv[2])throw new Error('Pass the path of the built app inside private/test-workspaces')
const dist=resolve(app,process.argv[2])
const root=mkdtempSync(join(app,'private/test-workspaces/phone-browser-'))
const python=join(app,'server/.venv/Scripts/python.exe')
const chrome=join(process.env.ProgramFiles??'C:/Program Files','Google/Chrome/Application/chrome.exe')
const processHandle=spawn(python,['-B','-u',join(app,'scripts/phone-access-browser-fixture.py'),root,dist],
  {cwd:app,windowsHide:true,stdio:['ignore','pipe','pipe']})
let log='',launchError
processHandle.stdout.on('data',chunk=>{log+=chunk.toString()})
processHandle.stderr.on('data',chunk=>{log+=chunk.toString()})
processHandle.on('error',error=>{launchError=error})
const finished=new Promise(done=>processHandle.once('close',done))
const ready=join(root,'fixture.json')
let context
try {
  const deadline=Date.now()+30000
  while(!existsSync(ready)&&processHandle.exitCode===null&&!launchError&&Date.now()<deadline) await delay(100)
  if(!existsSync(ready))throw new Error(`The loopback fixture did not start. ${launchError?.message??''}\n${log.slice(-2500)}`)
  const fixture=JSON.parse(readFileSync(ready,'utf8'))
  fixture.screenshot=join(root,'phone-overview.png')
  context=await chromium.launchPersistentContext(join(root,'chrome'),{
    ...(existsSync(chrome)?{executablePath:chrome}:{}),headless:true,serviceWorkers:'block',
    viewport:{width:1440,height:900},
    args:[`--ignore-certificate-errors-spki-list=${fixture.pin}`,'--disable-background-networking','--no-first-run'],
  })
  context.setDefaultTimeout(9000)
  const origins=new Set([fixture.pc_url,fixture.phone_url])
  await context.route('**/*',route=>origins.has(new URL(route.request().url()).origin)?route.continue():route.abort())
  const errors=[]
  context.on('page',page=>page.on('pageerror',error=>errors.push(error.message)))
  const result=await run(context.pages()[0],fixture.pc_url,fixture)
  if(errors.length)throw new Error(errors.join('\n'))
  const writes=JSON.parse(readFileSync(join(root,'mower-writes.json'),'utf8'))
  if(JSON.stringify(writes)!==JSON.stringify([['POST','/mowers/real-mower/actions',{data:{type:'Pause'}}]])){
    throw new Error('The phone sent an unexpected number of simulated mower commands')
  }
  console.log(JSON.stringify({...result,simulatedMowerWrites:writes.length,screenshot:fixture.screenshot}))
} catch(error) {
  console.error(String(error.message??error).replace(/\b\d{4} \d{4}\b/g,'[pairing code]'))
  process.exitCode=1
} finally {
  if(context)await context.close()
  writeFileSync(join(root,'stop'),'stop\n')
  const exit=await Promise.race([finished,delay(18000,'timeout',{ref:false})])
  if(exit!==0){console.error(`The fixture did not stop cleanly (${exit}).`);process.exitCode=1}
}
