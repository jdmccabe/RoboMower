// Run against the built app with no access to the service or hardware.
import {chromium} from '@playwright/test'
import {existsSync} from 'node:fs'
import {resolve} from 'node:path'
import assert from 'node:assert/strict'

const browser=await chromium.launch({headless:true,...(existsSync(chromium.executablePath())?{}:{channel:'msedge'})})
try {
  const page=await browser.newPage({serviceWorkers:'block'})
  page.setDefaultTimeout(7000)
  const errors=[],requests=[]
  page.on('pageerror',error=>errors.push(error.message))
  const mower={id:'fixture',name:'Fixture',model:'440 iQ'}
  const workspace={mode:'live',snapshot:{source:'cloud',mower,observed_at:new Date().toISOString(),
    source_timestamp:Date.now(),connected:true,status:{state:'STOPPED',activity:'STOPPED_IN_GARDEN',error_code:0},
    capabilities:{},calendar:[],work_areas:[],positions:[],settings:{},statistics:{},planner:{}},
    mowers:[],commands:[],recording:{active:false,count:0}}
  const job={id:'fixture-review',operation:'logger',mode:'diagnostic',status:'review',revision:0,
    expected_before_sha256:'a'.repeat(64),expected_after_sha256:'b'.repeat(64),steps:{},
    created_at:new Date().toISOString(),review_expires_at:new Date(Date.now()+900000).toISOString()}
  const report={status:'ready',mower_id:mower.id,native_busy:false,execution_available:true,jobs:[job]}
  await page.route('**/*',route=>{
    const url=new URL(route.request().url())
    if(url.origin!=='http://127.0.0.1:8321')return route.abort()
    const path=url.pathname
    if(path==='/api/workspace')return route.fulfill({json:workspace})
    if(path==='/api/firmware-jobs')return route.fulfill({json:report})
    if(path==='/api/firmware-jobs/start-logger'){
      requests.push(route.request().postDataJSON())
      return route.fulfill({status:202,json:{...report,native_busy:true,
        jobs:[{...job,status:'running',phase:'sources',revision:2}]}})
    }
    if(path==='/'||/^\/assets\/[\w.-]+$/.test(path))return route.fulfill({path:resolve('dist',path==='/'?'index.html':path.slice(1))})
    return route.fulfill({status:404,json:{detail:'Outside fixture'}})
  })
  await page.goto('http://127.0.0.1:8321/#/firmware')
  const panel=page.getByRole('region',{name:'Firmware installation jobs'})
  await panel.getByText('Review logger timing update',{exact:true}).click()
  const button=panel.getByText('Install logger timing update',{exact:true})
  assert.ok(await button.isDisabled())
  await panel.getByLabel('Mower PIN for this installation').fill('0123')
  assert.ok(await button.isDisabled())
  const checks=panel.getByRole('checkbox')
  assert.equal(await checks.count(),3)
  for(const check of await checks.all())await check.check()
  assert.equal(requests.length,0)
  await button.dblclick()
  await panel.getByText('Verify signed sources',{exact:true}).waitFor()
  assert.deepEqual(requests,[{expected_mower_id:mower.id,job_id:job.id,expected_revision:0,
    pin:'0123',safe_space:true,pico_detached:true,keep_stopped:true}])
  assert.equal(await panel.locator('input[type=password]').count(),0)
  workspace.access_role='phone'
  await page.reload()
  await panel.getByText('Logger timing update',{exact:true}).waitFor()
  assert.equal(await panel.locator('button,input').count(),0)
  assert.deepEqual(errors,[])
  console.log('Logger review, gated PIN submission, single handoff, progress and phone history passed.')
} finally {
  await browser.close()
}
