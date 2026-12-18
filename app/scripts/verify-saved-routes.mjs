// Exercise the real saved yard in the PC simulator. Keep all map data local.
import {chromium} from '@playwright/test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'

const browser=await chromium.launch({channel:'chrome',headless:true})
const page=await browser.newPage({viewport:{width:1440,height:980}}),errors=[]
page.setDefaultTimeout(185000)
page.on('pageerror',e=>errors.push(e.message))
await page.route('**/*',route=>{
  const url=new URL(route.request().url())
  if(url.origin==='http://127.0.0.1:8321'&&(!url.pathname.startsWith('/api/')||
      ['/api/simulation/yard','/api/simulation/run'].includes(url.pathname)))return route.continue()
  errors.push('Unexpected request')
  return route.abort()
})
try{
  const ready=page.waitForResponse(r=>r.url().endsWith('/simulation/yard'))
  await page.goto('http://127.0.0.1:8321/#/simulation')
  const yard=await (await ready).json()
  const areas=page.locator('form select').first()
  await areas.waitFor()
  const total=await areas.locator('option').count()
  assert.ok(total>0&&total===yard.features.filter(f=>f.kind==='work_area').length)
  for(let i=0;i<total;i++){
    await areas.selectOption({index:i})
    for(const [j,pattern] of ['stripes','contours','recorded'].entries()){
      await page.locator('form select').nth(1).selectOption(pattern)
      const response=pattern==='recorded'?null:page.waitForResponse(r=>r.url().endsWith('/simulation/run'))
      await page.locator('form button').click()
      await page.waitForFunction(n=>document.querySelectorAll('tbody tr').length===n||document.querySelector('[role=alert]'),j+1)
      if(await page.locator('[role=alert]').count())throw Error(await page.locator('[role=alert]').innerText())
      if(response){
        const result=await (await response).json()
        const {trace,returned,runs,missed_m2,reachable_m2,repeated_m2,travel_mm,cut_mm,distance_mm,duration_ms,turns}=result
        assert.ok(returned&&runs===1&&reachable_m2>0&&repeated_m2>0&&missed_m2===0)
        assert.ok(travel_mm>0&&cut_mm>0&&travel_mm+cut_mm===distance_mm&&turns>0)
        let [x,y]=yard.dock,now=0
        for(const [start,end,a,b,u,v,,,,flags] of trace){
          assert.ok(x===a&&y===b&&now<=start&&start<end)
          assert.ok(!(flags&(32|128))||flags&16)
          x=u;y=v;now=end
        }
        assert.ok(x===yard.dock[0]&&y===yard.dock[1]&&now===duration_ms)
        console.log({area:i,pattern,legs:trace.length,missed_m2,turns,distance_mm,duration_ms,
          traceDigest:createHash('sha256').update(JSON.stringify(trace)).digest('hex').slice(0,16)})
      }
      await page.getByLabel('Playback speed').selectOption('3600')
      await page.getByRole('button',{name:'Play',exact:true}).click()
      await page.waitForFunction(()=>+document.querySelector('input[type=range]').value>0)
      await page.getByRole('button',{name:'Finish'}).click()
      if(response){
        await page.getByText(/Finished · At charger · blade off/).waitFor()
        for(const mode of ['cut','travel','home']){
          assert.ok(await page.locator('[data-sim-progress="'+mode+'"] path').evaluateAll(
            elements=>elements.some(p=>p.getAttribute('d').includes('L'))))
        }
      }
      await page.getByLabel('Simulation layer').selectOption('visits')
      await page.locator('[data-sim-age]').first().waitFor({state:'attached'})
      await page.getByRole('button',{name:'Reset'}).click()
      assert.equal(await page.locator('input[type=range]').inputValue(),'0')
    }
  }
  assert.deepEqual(errors,[])
  console.log('Saved yard browser checks passed across',total,'areas.')
}finally{await browser.close()}
